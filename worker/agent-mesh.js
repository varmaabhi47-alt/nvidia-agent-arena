const AGENT_IDS = [
  "mission_commander","chief_engineer","requirements_challenger",
  "first_principles_engineer","science_intelligence","mechanism_engineer",
  "systems_architect","solution_designer","process_engineer","test_engineer",
  "verification_engineer","red_team","integration_synthesizer"
];

function bots(env) {
  try {
    const value = JSON.parse(env.AGENT_BOTS_JSON || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}
function botConfig(env, slug) {
  if (!AGENT_IDS.includes(slug)) return null;
  const value = bots(env)[slug];
  return value && typeof value.token === "string" && value.token &&
    typeof value.webhook_secret === "string" && value.webhook_secret
    ? value : null;
}
function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
  });
}
async function secretEqual(a, b) {
  if (!a || !b || typeof a !== "string" || typeof b !== "string") return false;
  const enc = new TextEncoder();
  const [x,y] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(a)),
    crypto.subtle.digest("SHA-256", enc.encode(b))
  ]);
  const xa=new Uint8Array(x), ya=new Uint8Array(y); let diff=0;
  for(let i=0;i<xa.length;i++) diff |= xa[i]^ya[i];
  return diff===0;
}
async function api(token, method, payload) {
  const response = await fetch("https://api.telegram.org/bot"+token+"/"+method, {
    method:"POST", headers:{"content-type":"application/json"}, body:JSON.stringify(payload)
  });
  const data=await response.json();
  if(!response.ok || !data.ok) throw new Error("Telegram "+method+" failed: "+String(data.description||response.status));
  return data.result;
}
export async function sendAgentMessage(env, slug, chatId, message) {
  const config=botConfig(env,slug);
  if(!config) {
    if(env.TELEGRAM_BOT_TOKEN) {
      const response=await fetch("https://api.telegram.org/bot"+env.TELEGRAM_BOT_TOKEN+"/sendMessage",{
        method:"POST",headers:{"content-type":"application/json"},
        body:JSON.stringify({chat_id:chatId,text:String(message).slice(0,4000),disable_web_page_preview:true})
      });
      if(!response.ok) throw new Error("Legacy Telegram delivery failed.");
      return;
    }
    throw new Error("Bot token is not configured for "+slug+".");
  }
  return api(config.token,"sendMessage",{
    chat_id:chatId,text:String(message).slice(0,4000),disable_web_page_preview:true
  });
}
async function dispatch(env) {
  if(!env.ARENA_GITHUB_TOKEN) return {ok:false,reason:"missing_token"};
  const ref=env.ARENA_RUNNER_REF || "main";
  const response=await fetch("https://api.github.com/repos/varmaabhi47-alt/nvidia-agent-arena/actions/workflows/telegram-agent.yml/dispatches",{
    method:"POST",
    headers:{
      "Accept":"application/vnd.github+json","Authorization":"Bearer "+env.ARENA_GITHUB_TOKEN,
      "X-GitHub-Api-Version":"2022-11-28","Content-Type":"application/json","User-Agent":"NVIDIA-Agent-Arena-Agent-Mesh"
    },
    body:JSON.stringify({ref,inputs:{register_webhook:"false"}})
  });
  return response.status===204?{ok:true,ref}:{ok:false,status:response.status,detail:(await response.text()).slice(0,300)};
}
export async function handleAgentWebhook(request,env,slug) {
  const config=botConfig(env,slug);
  if(!config || !env.DB || !env.TELEGRAM_INTERNAL_SECRET) return json({error:"Agent bot is not configured."},503);
  if(!await secretEqual(request.headers.get("X-Telegram-Bot-Api-Secret-Token"),config.webhook_secret)) return json({error:"Unauthorized"},403);
  let update; try{update=await request.json()}catch{return json({ok:true})}
  const message=update && update.message;
  if(!message || !message.chat || !message.from || typeof message.text!=="string" || message.chat.type!=="private") return json({ok:true});
  const userId=String(message.from.id), chatId=String(message.chat.id), text=message.text.trim();
  if(!text) return json({ok:true});
  const allowed=(env.TELEGRAM_ALLOWED_USER_IDS||"").split(",").map(x=>x.trim()).filter(Boolean);
  if(!allowed.includes(userId)) {
    try{await api(config.token,"sendMessage",{chat_id:chatId,text:"This private Agent Arena bot is not enabled for your Telegram account."})}catch{}
    return json({ok:true});
  }
  if(/^\/(start|help)(?:@\w+)?$/i.test(text)) {
    try{await api(config.token,"sendMessage",{chat_id:chatId,text:"You are talking directly to "+slug.replace(/_/g," ")+". Send a message to start a private agent session. The other agents collaborate through Arena's shared mission bus."})}catch{}
    return json({ok:true});
  }
  if(text.length>5000) {
    try{await api(config.token,"sendMessage",{chat_id:chatId,text:"Please keep each message under 5,000 characters."})}catch{}
    return json({ok:true});
  }
  const updateId=Number.isSafeInteger(update.update_id)?String(update.update_id):"";
  if(updateId) {
    const duplicate=await env.DB.prepare("SELECT job_id FROM agent_job_meta WHERE agent_slug=? AND telegram_update_id=?").bind(slug,updateId).first();
    if(duplicate) return json({ok:true,duplicate:true,job_id:duplicate.job_id});
  }
  const now=Date.now();
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS telegram_jobs (job_id TEXT PRIMARY KEY, update_id INTEGER UNIQUE, chat_id TEXT NOT NULL, user_id TEXT NOT NULL, task TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed')), created_at INTEGER NOT NULL, finished_at INTEGER)").run();
  const jobId=crypto.randomUUID();
  try {
    // Atomically claim the single mission slot; a read-then-insert check races under concurrent webhooks.
    const inserted=await env.DB.prepare("INSERT INTO telegram_jobs(job_id,update_id,chat_id,user_id,task,status,created_at) SELECT ?,NULL,?,?,?,'queued',? WHERE (SELECT COUNT(*) FROM telegram_jobs WHERE status IN ('queued','running'))=0")
      .bind(jobId,chatId,userId,"@"+slug+" "+text,now).run();
    if(!inserted.meta || inserted.meta.changes!==1) {
      try{await api(config.token,"sendMessage",{chat_id:chatId,text:"Arena is processing another mission. Your message has not been queued; please retry when it finishes."})}catch{}
      return json({ok:true,busy:true});
    }
    await env.DB.prepare("INSERT INTO agent_job_meta(job_id,agent_slug,chat_id,created_at,telegram_update_id) VALUES(?,?,?,?,?)")
      .bind(jobId,slug,chatId,now,updateId||null).run();
    await env.DB.prepare("INSERT INTO agent_messages(message_id,job_id,from_agent,to_agent,message_type,content,created_at,delivery_status) VALUES(?,?, 'user', ?, 'user_message', ?, ?, 'accepted')")
      .bind(crypto.randomUUID(),jobId,slug,text,now).run();
  } catch(error) {
    try{await api(config.token,"sendMessage",{chat_id:chatId,text:"I couldn't save this message. Please retry."})}catch{}
    return json({ok:false,error:"queue_failed"},503);
  }
  await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'busy',?)").bind(slug,now).run();
  const started=await dispatch(env);
  try{await api(config.token,"sendMessage",{chat_id:chatId,text:started.ok?"Message received. I'm joining the Arena mission now.":"Message saved, but GitHub Actions could not start the runner. Check the Arena runner token and workflow permissions."})}catch{}
  return json({ok:true,job_id:jobId,dispatched:started.ok});
}
export async function handleAgentInternal(request,env,url) {
  const expected="Bearer "+(env.TELEGRAM_INTERNAL_SECRET||"");
  if(!env.TELEGRAM_INTERNAL_SECRET || !await secretEqual(request.headers.get("Authorization")||"",expected)) return json({error:"Unauthorized"},401);
  if(!env.DB) return json({error:"D1 is not configured."},503);
  if(request.method==="POST" && url.pathname==="/internal/agents/register") {
    const configured=bots(env), results=[];
    for(const slug of AGENT_IDS) {
      const c=botConfig(env,slug);
      if(!c){results.push({agent:slug,ok:false,reason:"missing_config"});continue}
      const webhook=new URL("/telegram/agent/"+slug,url.origin).toString();
      try {
        await api(c.token,"setWebhook",{url:webhook,secret_token:c.webhook_secret,allowed_updates:["message"],drop_pending_updates:false});
        results.push({agent:slug,ok:true,webhook});
      } catch(e){results.push({agent:slug,ok:false,reason:String(e.message||e).slice(0,180)})}
    }
    return json({ok:results.every(x=>x.ok),configured:Object.keys(configured).length,agents:results});
  }
  if(request.method==="POST" && url.pathname==="/internal/agents/event") {
    let body;try{body=await request.json()}catch{return json({error:"Invalid JSON"},400)}
    const jobId=String(body.job_id||""), from=String(body.agent||"").toLowerCase();
    const content=typeof body.text==="string"?body.text.trim():"";
    const recipients=Array.isArray(body.to)?body.to.map(x=>String(x).toLowerCase()).filter(x=>AGENT_IDS.includes(x)&&x!==from):[];
    if(!/^[0-9a-f-]{36}$/i.test(jobId)||!AGENT_IDS.includes(from)||!content) return json({error:"Invalid agent event"},400);
    const job=await env.DB.prepare("SELECT chat_id,status FROM telegram_jobs WHERE job_id=?").bind(jobId).first();
    if(!job||job.status!=="running") return json({error:"Job not active"},404);
    const now=Date.now();
    await env.DB.prepare("INSERT INTO agent_messages(message_id,job_id,from_agent,to_agent,message_type,content,created_at,delivery_status) VALUES(?,?,?,NULL,'agent_contribution',?,?,'stored')")
      .bind(crypto.randomUUID(),jobId,from,content,now).run();
    for(const recipient of recipients) {
      await env.DB.prepare("INSERT INTO agent_messages(message_id,job_id,from_agent,to_agent,message_type,content,created_at,delivery_status) VALUES(?,?,?,?,'agent_direct_message',?,?,'stored')")
        .bind(crypto.randomUUID(),jobId,from,recipient,content,now).run();
    }
    await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'idle',?)").bind(from,now).run();
    for(const recipient of recipients) {
      await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'busy',?)").bind(recipient,now).run();
    }
    const meta=await env.DB.prepare("SELECT agent_slug FROM agent_job_meta WHERE job_id=?").bind(jobId).first();
    const toLine=recipients.length?"\n↳ To: "+recipients.map(x=>x.replace(/_/g," ")).join(", "):"";
    try {
      await sendAgentMessage(env,from,job.chat_id,"✦ "+from.replace(/_/g," ").toUpperCase()+toLine+"\n\n"+content);
      return json({ok:true,stored_for:recipients.length,personal_agent:meta&&meta.agent_slug||null});
    } catch(error) {
      return json({ok:false,stored:true,delivery_error:String(error.message||error).slice(0,180)},502);
    }
  }
  if(request.method==="GET" && url.pathname==="/internal/agents/inbox") {
    const agent=String(url.searchParams.get("agent")||"").toLowerCase();
    const jobId=String(url.searchParams.get("job_id")||"");
    if(!AGENT_IDS.includes(agent)||!/^[0-9a-f-]{36}$/i.test(jobId)) return json({error:"Valid agent and job_id are required."},400);
    const rows=await env.DB.prepare("SELECT message_id,from_agent,to_agent,message_type,content,created_at,delivery_status FROM agent_messages WHERE job_id=? AND (to_agent=? OR from_agent=? OR from_agent='user') ORDER BY created_at ASC LIMIT 100")
      .bind(jobId,agent,agent).all();
    return json({agent,job_id:jobId,messages:rows.results||[]});
  }
  if(request.method==="GET" && url.pathname==="/internal/agents/status") {
    const rows=await env.DB.prepare("SELECT agent_id,status,updated_at FROM agent_presence ORDER BY agent_id").all();
    return json({agents:rows.results||[]});
  }
  return json({error:"Not found"},404);
}
export const AGENT_IDS_LIST = AGENT_IDS;
