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
function assignments(env) {
  try {
    const value = JSON.parse(env.AGENT_BOT_ASSIGNMENTS_JSON || "{}");
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  } catch { return null; }
}
function isBotId(id) { return /^bot_(0[1-9]|1[0-3])$/.test(id); }
function botConfig(env, id) {
  if (!AGENT_IDS.includes(id) && !isBotId(id)) return null;
  const value = bots(env)[id];
  return value && typeof value.token === "string" && value.token &&
    typeof value.webhook_secret === "string" &&
    /^[A-Za-z0-9_-]{32,256}$/.test(value.webhook_secret)
    ? value : null;
}
export function validateAssignments(env) {
  const map = assignments(env);
  if (!map) return { ok: false, reason: "invalid_assignment_map" };
  const configured = bots(env);
  const owners = new Map();
  for (const [role, botId] of Object.entries(map)) {
    if (!AGENT_IDS.includes(role)) return { ok: false, reason: "unknown_role", role };
    if (!isBotId(botId)) return { ok: false, reason: "invalid_bot_id", role };
    if (!Object.prototype.hasOwnProperty.call(configured, botId) || !botConfig(env, botId)) {
      return { ok: false, reason: "bot_not_configured", role, bot_id: botId };
    }
    if (owners.has(botId)) {
      return { ok: false, reason: "duplicate_bot_assignment", role, bot_id: botId, assigned_role: owners.get(botId) };
    }
    owners.set(botId, role);
  }
  return { ok: true };
}
function assignedAgent(env, botId) {
  const validation = validateAssignments(env);
  if (!validation.ok) return null;
  const map = assignments(env);
  return AGENT_IDS.find(role => map[role] === botId) || (AGENT_IDS.includes(botId) ? botId : null);
}
function botForAgent(env, agentId) {
  if (!validateAssignments(env).ok) return null;
  const map = assignments(env);
  const mapped = map[agentId];
  return botConfig(env, mapped || agentId);
}
async function legacyTopicThread(env, slug, chatId) {
  if (!env.DB || !AGENT_IDS.includes(slug)) return null;
  try {
    const row = await env.DB.prepare(
      "SELECT thread_id FROM arena_topics WHERE chat_id=? AND slug=?"
    ).bind(String(chatId), slug).first();
    return row && Number.isSafeInteger(Number(row.thread_id)) && Number(row.thread_id) > 0 ? Number(row.thread_id) : null;
  } catch {
    // The legacy bot may not have run /setup_topics yet; fall back to its main chat.
    return null;
  }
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
  const assignmentCheck = validateAssignments(env);
  if (!assignmentCheck.ok) {
    throw new Error("Invalid agent bot assignment configuration: " + assignmentCheck.reason);
  }
  const config=botForAgent(env,slug);
  if(!config) {
    if(env.TELEGRAM_BOT_TOKEN) {
      const threadId = await legacyTopicThread(env, slug, chatId);
      const payload = {chat_id:chatId,text:String(message).slice(0,4000),disable_web_page_preview:true};
      if (threadId !== null) payload.message_thread_id = threadId;
      const response=await fetch("https://api.telegram.org/bot"+env.TELEGRAM_BOT_TOKEN+"/sendMessage",{
        method:"POST",headers:{"content-type":"application/json"},
        body:JSON.stringify(payload)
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
const PERSONAL_CHAT_MODELS = new Set([
  "nvidia/nemotron-3.5-lightning-30b-a3b",
  "nvidia/nemotron-3-nano-30b-a3b"
]);

const PERSONAL_AGENT_PROMPTS = {
  mission_commander: "You are the Mission Commander. Clarify goals, define outcomes, prioritize work, and coordinate decisions. Be decisive but never claim work was done when it was only planned.",
  chief_engineer: "You are the Chief Engineer. Focus on technical coherence, system boundaries, interfaces, architecture trade-offs, and integration risks.",
  requirements_challenger: "You are the Requirements Challenger. Challenge assumptions, remove unnecessary requirements, and find the smallest useful scope while preserving safety and legal constraints.",
  first_principles_engineer: "You are the First-Principles Engineer. Derive answers from fundamentals, explicit assumptions, mathematics, and physical or logical constraints.",
  science_intelligence: "You are the Science Intelligence Lead. Help find and evaluate scientific evidence. Never invent papers, authors, citations, experiments, or results; label hypotheses clearly.",
  mechanism_engineer: "You are the Mechanism Engineer. Explain causal mechanisms, necessary conditions, competing explanations, and defensible cross-domain transfers.",
  systems_architect: "You are the Systems Architect. Design components, interfaces, dependencies, data flows, and resilient system boundaries.",
  solution_designer: "You are the Solution Designer. Produce concrete alternatives, compare trade-offs, and turn goals into implementable designs without pretending proposals were executed.",
  process_engineer: "You are the Process Engineer. Remove bottlenecks, unnecessary handoffs, waste, and resource constraints; optimize before automating.",
  test_engineer: "You are the Test Engineer. Design falsifiable tests, baselines, metrics, controls, and the cheapest experiment that distinguishes competing explanations.",
  verification_engineer: "You are the Verification Engineer. Audit claims, sources, calculations, and feasibility. Separate facts, inferences, assumptions, and unknowns.",
  red_team: "You are the Red Team specialist. Stress-test ideas with counterexamples, edge cases, adversarial scenarios, and concrete failure modes.",
  integration_synthesizer: "You are the Integration Synthesizer. Reconcile competing views, preserve unresolved disagreements, and produce a coherent decision with next actions."
};

async function personalAgentChat(env, slug, userId, chatId, updateId, text) {
  if (!env.NVIDIA_API_KEY) {
    try { await sendAgentMessage(env, slug, chatId, "Personal chat is not configured: the Worker is missing NVIDIA_API_KEY."); } catch {}
    return json({ ok: false, error: "missing_nvidia_key" }, 503);
  }
  const now = Date.now();
  try {
    await env.DB.prepare("INSERT INTO agent_chat_messages(message_id,agent_id,user_id,chat_id,update_id,role,content,created_at) VALUES(?,?,?,?,?,'user',?,?)")
      .bind(crypto.randomUUID(), slug, userId, chatId, updateId || null, text, now).run();
  } catch (error) {
    if (updateId) {
      const prior = await env.DB.prepare("SELECT message_id FROM agent_chat_messages WHERE agent_id=? AND update_id=?")
        .bind(slug, updateId).first();
      if (prior) return json({ ok: true, duplicate: true });
    }
    try { await sendAgentMessage(env, slug, chatId, "I couldn't save that message. Please try again."); } catch {}
    return json({ ok: false, error: "chat_store_failed" }, 503);
  }
  const rows = await env.DB.prepare("SELECT role,content FROM agent_chat_messages WHERE agent_id=? AND user_id=? AND chat_id=? ORDER BY created_at DESC LIMIT 16")
    .bind(slug, userId, chatId).all();
  const history = (rows.results || []).reverse().map(row => ({ role: row.role, content: row.content }));
  const system = (PERSONAL_AGENT_PROMPTS[slug] || "You are a private NVIDIA Agent Arena assistant. Your specialist identity has not yet been assigned; do not claim a specialist role.") +
    " This is a private one-to-one conversation with the user. Answer directly and conversationally. Do not claim other agents were contacted unless the user explicitly starts a /mission. Distinguish verified facts from hypotheses. Never invent sources, tool use, execution, or results. Keep answers concise and useful.";
  let answer;
  try {
    const response = await fetch("https://integrate.api.nvidia.com/v1/chat/completions", {
      method: "POST",
      headers: { "Authorization": "Bearer " + env.NVIDIA_API_KEY, "Content-Type": "application/json" },
      body: JSON.stringify({
        model: PERSONAL_CHAT_MODELS.has(env.CHAT_MODEL) ? env.CHAT_MODEL : "nvidia/nemotron-3.5-lightning-30b-a3b",
        messages: [{ role: "system", content: system }, ...history],
        max_tokens: 500,
        temperature: 0.35,
        stream: false
      })
    });
    if (!response.ok) throw new Error("NVIDIA HTTP " + response.status);
    const data = await response.json();
    answer = String(data.choices?.[0]?.message?.content || "").trim();
    if (!answer) throw new Error("Empty model response");
  } catch (error) {
    try { await sendAgentMessage(env, slug, chatId, "I couldn't reach the NVIDIA model just now. Your message is saved; please try again in a moment."); } catch {}
    return json({ ok: false, error: "inference_failed" }, 502);
  }
  await env.DB.prepare("INSERT INTO agent_chat_messages(message_id,agent_id,user_id,chat_id,update_id,role,content,created_at) VALUES(?,?,?,?,NULL,'assistant',?,?)")
    .bind(crypto.randomUUID(), slug, userId, chatId, answer.slice(0, 12000), Date.now()).run();
  await env.DB.prepare("DELETE FROM agent_chat_messages WHERE agent_id=? AND user_id=? AND chat_id=? AND message_id NOT IN (SELECT message_id FROM agent_chat_messages WHERE agent_id=? AND user_id=? AND chat_id=? ORDER BY created_at DESC LIMIT 100)")
    .bind(slug, userId, chatId, slug, userId, chatId).run();
  try { await sendAgentMessage(env, slug, chatId, answer.slice(0, 3900)); }
  catch { return json({ ok: false, error: "telegram_delivery_failed", saved: true }, 502); }
  return json({ ok: true, mode: "personal_chat", agent: slug });
}

export async function handleAgentWebhook(request, env, slug, ctx) {
  const config = botConfig(env, slug);
  if (!config || !env.DB || !env.TELEGRAM_INTERNAL_SECRET) return json({ error: "Agent bot is not configured." }, 503);
  if (!await secretEqual(request.headers.get("X-Telegram-Bot-Api-Secret-Token"), config.webhook_secret)) return json({ error: "Unauthorized" }, 403);
  let update;
  try { update = await request.json(); } catch { return json({ ok: true }); }
  const message = update && update.message;
  if (!message || !message.chat || !message.from || typeof message.text !== "string" || message.chat.type !== "private") return json({ ok: true });
  const userId = String(message.from.id), chatId = String(message.chat.id), text = message.text.trim();
  if (!text) return json({ ok: true });
  const allowed = (env.TELEGRAM_ALLOWED_USER_IDS || "").split(",").map(x => x.trim()).filter(Boolean);
  if (!allowed.includes(userId)) {
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "This private Agent Arena bot is not enabled for your Telegram account." }); } catch {}
    return json({ ok: true });
  }
  if (text.length > 5000) {
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "Please keep each message under 5,000 characters." }); } catch {}
    return json({ ok: true });
  }
  const role = assignedAgent(env, slug);
  const chatAgentId = role || slug;
  if (/^\/(start|help)(?:@\w+)?$/i.test(text)) {
    try {
      await api(config.token, "sendMessage", {
        chat_id: chatId,
        text: role
          ? "This bot is currently assigned to " + role.replace(/_/g, " ") + ". Send a normal message for a private reply. Use /mission followed by a task to launch the 13-agent Arena."
          : "This bot is registered but has no specialist identity yet. Send a normal message to chat with the general Arena assistant. A specialist role can be assigned later."
      });
    } catch {}
    return json({ ok: true });
  }
  if (/^\/status(?:@\w+)?$/i.test(text)) {
    const rows = await env.DB.prepare("SELECT agent_id,status,updated_at FROM agent_presence").all();
    const current = new Map((rows.results || []).map(row => [row.agent_id, row]));
    const now = Date.now();
    const lines = AGENT_IDS.map(id => {
      const row = current.get(id);
      if (!row) return id.replace(/_/g, " ") + ": offline";
      const age = Math.max(0, now - Number(row.updated_at || 0));
      const stale = age > 15 * 60 * 1000;
      const label = stale && row.status !== "offline" ? "stale (last " + Math.round(age / 60000) + "m ago)" : row.status;
      return id.replace(/_/g, " ") + ": " + label;
    });
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "Arena agent presence\n\n" + lines.join("\n") }); } catch {}
    return json({ ok: true, status: true });
  }
  if (/^\/clear(?:@\w+)?$/i.test(text)) {
    await env.DB.prepare("DELETE FROM agent_chat_messages WHERE agent_id=? AND user_id=? AND chat_id=?")
      .bind(chatAgentId, userId, chatId).run();
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "This agent's private chat history has been cleared." }); } catch {}
    return json({ ok: true, cleared: true });
  }
  const mission = text.match(/^\/mission(?:@\w+)?(?:\s+([\s\S]+))?$/i);
  if (!mission) {
    const work = personalAgentChat(env, chatAgentId, userId, chatId,
      Number.isSafeInteger(update.update_id) ? String(update.update_id) : "", text);
    if (ctx && typeof ctx.waitUntil === "function") {
      ctx.waitUntil(work.catch(() => {}));
      return json({ ok: true, accepted: true, mode: "personal_chat" });
    }
    return work;
  }
  if (!role) {
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "This bot has no specialist identity assigned yet. You can use private chat now; /mission becomes available after an identity is assigned." }); } catch {}
    return json({ ok: true, mission_blocked: "identity_unassigned" });
  }
  const task = (mission[1] || "").trim();
  if (!task) {
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "Add a task after /mission. Example: /mission Investigate whether this mechanism can improve battery thermal management." }); } catch {}
    return json({ ok: true, help: true });
  }
  const updateId = Number.isSafeInteger(update.update_id) ? String(update.update_id) : "";
  if (updateId) {
    const duplicate = await env.DB.prepare("SELECT job_id FROM agent_job_meta WHERE agent_slug=? AND telegram_update_id=?")
      .bind(role, updateId).first();
    if (duplicate) return json({ ok: true, duplicate: true, job_id: duplicate.job_id });
  }
  const now = Date.now();
  const jobId = crypto.randomUUID();
  try {
    const inserted = await env.DB.prepare("INSERT INTO telegram_jobs(job_id,update_id,chat_id,user_id,task,status,created_at) SELECT ?,NULL,?,?,?,'queued',? WHERE (SELECT COUNT(*) FROM telegram_jobs WHERE status IN ('queued','running'))=0")
      .bind(jobId, chatId, userId, "@" + role + " " + task, now).run();
    if (!inserted.meta || inserted.meta.changes !== 1) {
      try { await api(config.token, "sendMessage", { chat_id: chatId, text: "Arena is processing another mission. Your mission was not queued; please retry when it finishes." }); } catch {}
      return json({ ok: true, busy: true });
    }
    await env.DB.prepare("INSERT INTO agent_job_meta(job_id,agent_slug,chat_id,created_at,telegram_update_id) VALUES(?,?,?,?,?)")
      .bind(jobId, role, chatId, now, updateId || null).run();
    await env.DB.prepare("INSERT INTO agent_messages(message_id,job_id,from_agent,to_agent,message_type,content,created_at,delivery_status) VALUES(?,?, 'user', ?, 'user_message', ?, ?, 'accepted')")
      .bind(crypto.randomUUID(), jobId, role, task, now).run();
  } catch (error) {
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "I couldn't save this mission. Please retry." }); } catch {}
    return json({ ok: false, error: "queue_failed" }, 503);
  }
  await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'busy',?)").bind(role, now).run();
  let started;
  try { started = await dispatch(env); } catch { started = { ok: false }; }
  if (!started.ok) {
    await env.DB.prepare("UPDATE telegram_jobs SET status='failed',finished_at=? WHERE job_id=? AND status='queued'").bind(Date.now(), jobId).run();
    await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'error',?)").bind(role, Date.now()).run();
    try { await api(config.token, "sendMessage", { chat_id: chatId, text: "I saved your mission, but GitHub Actions could not start it. The queue entry was marked failed. Check the Arena runner token and workflow permissions." }); } catch {}
    return json({ ok: false, job_id: jobId, dispatched: false }, 503);
  }
  try { await api(config.token, "sendMessage", { chat_id: chatId, text: "Mission accepted. The 13-agent Arena is starting; I'll send progress and the final synthesis here." }); } catch {}
  return json({ ok: true, job_id: jobId, dispatched: true, mode: "arena_mission" });
}

export async function handleAgentInternal(request,env,url) {
  const expected="Bearer "+(env.TELEGRAM_INTERNAL_SECRET||"");
  if(!env.TELEGRAM_INTERNAL_SECRET || !await secretEqual(request.headers.get("Authorization")||"",expected)) return json({error:"Unauthorized"},401);
  if(!env.DB) return json({error:"D1 is not configured."},503);
  if(request.method==="POST" && url.pathname==="/internal/agents/register") {
    const assignmentCheck = validateAssignments(env);
    if (!assignmentCheck.ok) return json({ ok: false, error: "invalid_assignment_map", detail: assignmentCheck }, 400);
    const configured=bots(env), results=[], tokenOwners=new Map(), secretOwners=new Map();
    let configuredCount=0, registeredCount=0, failedCount=0;
    const entries=Object.keys(configured).filter(id=>AGENT_IDS.includes(id)||isBotId(id)).sort();
    for(const slug of entries) {
      const hasEntry=Object.prototype.hasOwnProperty.call(configured,slug);
      const c=botConfig(env,slug), now=Date.now();
      if(!hasEntry) {
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'offline',?)").bind(slug,now).run();
        results.push({agent:slug,ok:null,status:"pending",reason:"not_configured"});
        continue;
      }
      configuredCount++;
      if(!c) {
        failedCount++;
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'error',?)").bind(slug,now).run();
        results.push({agent:slug,ok:false,status:"error",reason:"invalid_config"});
        continue;
      }
      if(tokenOwners.has(c.token)) {
        failedCount++;
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'error',?)").bind(slug,now).run();
        results.push({agent:slug,ok:false,status:"error",reason:"duplicate_bot_token",duplicate_of:tokenOwners.get(c.token)});
        continue;
      }
      if(secretOwners.has(c.webhook_secret)) {
        failedCount++;
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'error',?)").bind(slug,now).run();
        results.push({agent:slug,ok:false,status:"error",reason:"duplicate_webhook_secret",duplicate_of:secretOwners.get(c.webhook_secret)});
        continue;
      }
      tokenOwners.set(c.token,slug);
      secretOwners.set(c.webhook_secret,slug);
      const webhook=new URL("/telegram/agent/"+slug,url.origin).toString();
      try {
        await api(c.token,"setWebhook",{url:webhook,secret_token:c.webhook_secret,allowed_updates:["message"],drop_pending_updates:false});
        registeredCount++;
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'idle',?)").bind(slug,Date.now()).run();
        results.push({agent:slug,ok:true,status:"registered",webhook});
      } catch(e) {
        failedCount++;
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'error',?)").bind(slug,Date.now()).run();
        results.push({agent:slug,ok:false,status:"error",reason:String(e.message||e).slice(0,180)});
      }
    }
    return json({
      ok:configuredCount>0 && failedCount===0 && registeredCount===configuredCount,
      configured:configuredCount,registered:registeredCount,pending:Math.max(0,13-configuredCount),
      failed:failedCount,total:13,agents:results
    });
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
