import { handleAgentWebhook, handleAgentInternal, sendAgentMessage } from "./agent-mesh.js";
const PAGE = "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">\n<meta name=\"theme-color\" content=\"#090d16\"><title>Agent Arena — Fast Chat</title>\n<style>\n:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,sans-serif;background:#090d16;color:#e8edf7}\n*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(ellipse at 20% 0%,#14213a 0,transparent 42%),#090d16}\n.shell{max-width:900px;margin:auto;min-height:100vh;display:flex;flex-direction:column;padding:0 16px}\nheader{display:flex;align-items:center;justify-content:space-between;padding:18px 0;border-bottom:1px solid #202b3c;gap:12px}\n.brand{display:flex;align-items:center;gap:11px}.mark{width:38px;height:38px;border-radius:12px;background:linear-gradient(135deg,#65d5c2,#5277ef);display:grid;place-items:center;color:#06111c;font-weight:900}\nh1{font-size:15px;margin:0;letter-spacing:.2px}.sub{font-size:11px;color:#91a0b7;margin-top:3px}\n.tools{display:flex;gap:8px;align-items:center}button,select,input{font:inherit}\nselect,.ghost{background:#111a29;color:#dce6f7;border:1px solid #29364a;border-radius:10px;padding:9px 11px;font-size:12px}\nmain{flex:1;display:flex;flex-direction:column;min-height:0}.welcome{margin:auto;text-align:center;max-width:520px;padding:42px 12px}.orb{width:62px;height:62px;border-radius:20px;background:linear-gradient(135deg,#1f756e,#3558ad);display:grid;place-items:center;font-size:28px;margin:0 auto 18px}\nh2{font-size:25px;margin:0 0 10px}.welcome p{color:#9aa9bf;line-height:1.6;font-size:14px}.chips{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:20px}.chip{background:#111a29;border:1px solid #26364b;border-radius:999px;padding:9px 12px;color:#bdcbe0;font-size:12px;cursor:pointer}\n#messages{display:flex;flex-direction:column;gap:18px;padding:24px 0 18px;flex:1}.msg{display:flex;gap:11px;align-items:flex-start;max-width:100%}.avatar{width:29px;height:29px;flex:0 0 29px;border-radius:10px;background:#18283c;display:grid;place-items:center;font-size:12px;color:#85d9ce}.msg.user .avatar{background:#263354;color:#b8c8ff}.bubble{min-width:0;max-width:calc(100% - 42px);line-height:1.65;font-size:14px;white-space:pre-wrap;overflow-wrap:anywhere}.who{font-size:11px;color:#8394ad;margin-bottom:5px}.msg.user .bubble{color:#dfe8fa}.msg.assistant .bubble{color:#e8edf7}.cursor{display:inline-block;width:7px;height:15px;background:#71d8ca;vertical-align:-2px;margin-left:2px;animation:blink 1s steps(2) infinite}@keyframes blink{50%{opacity:0}}\n.composer{position:sticky;bottom:0;padding:12px 0 max(14px,env(safe-area-inset-bottom));background:linear-gradient(transparent,#090d16 20%)}\n.panel{border:1px solid #2b394e;background:#101827;border-radius:16px;padding:10px;box-shadow:0 14px 50px #0005}\ntextarea{width:100%;resize:none;min-height:54px;max-height:180px;border:0;outline:0;background:transparent;color:#edf3ff;padding:7px 8px;font-size:14px;line-height:1.5}\n.bottom{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:4px 2px 0}.hint{font-size:10px;color:#73839b}\n.send{border:0;border-radius:11px;background:#72d7c7;color:#07131b;font-weight:750;padding:10px 17px;cursor:pointer}.send:disabled{opacity:.45;cursor:default}\n.status{font-size:11px;color:#8da0b9;padding:0 3px 8px;min-height:20px}.foot{font-size:10px;color:#64738a;text-align:center;padding:8px 0 16px}\na{color:#88cfc5}.hidden{display:none!important}\n@media(min-width:700px){.shell{padding:0 28px}#messages{padding:32px 0}.bubble{font-size:15px}}\n</style>\n</head>\n<body><div class=\"shell\">\n<header><div class=\"brand\"><div class=\"mark\">A</div><div><h1>AGENT ARENA</h1><div class=\"sub\">FAST CHAT · NVIDIA NIM</div></div></div>\n<div class=\"tools\"><select id=\"model\" aria-label=\"Model\"><option value=\"nvidia/nemotron-3.5-lightning-30b-a3b\">Lightning · fast</option><option value=\"nvidia/nemotron-3-nano-30b-a3b\">Nemotron Nano</option></select><button class=\"ghost\" id=\"new\">New chat</button></div></header>\n<main><div id=\"welcome\" class=\"welcome\"><div class=\"orb\">✦</div><h2>Think out loud.</h2><p>Your fast research companion is ready. Ask a question and watch the answer arrive live. This chat stays in this browser.</p><div class=\"chips\"><button class=\"chip\">Explain a difficult idea simply</button><button class=\"chip\">Challenge my hypothesis</button><button class=\"chip\">Find an unusual connection</button></div></div><div id=\"messages\" class=\"hidden\"></div></main>\n<div class=\"composer\"><div class=\"status\" id=\"status\">Ready · replies stream as they are generated</div><div class=\"panel\"><textarea id=\"prompt\" placeholder=\"Message Agent Arena…\" rows=\"2\"></textarea><div class=\"bottom\"><span class=\"hint\">Enter to send · Shift + Enter for newline</span><button class=\"send\" id=\"send\">Send ↑</button></div></div></div>\n<div class=\"foot\">Fast chat uses one model call. For the full 13-agent debate, use the Research Chat issue. <a href=\"https://github.com/varmaabhi47-alt/nvidia-agent-arena/issues/1\" target=\"_blank\" rel=\"noopener\">Open research room ↗</a></div>\n</div>\n<script>\nconst $=id=>document.getElementById(id);\nconst KEY=\"arena-fast-chat-v1\", AUTH=\"arena-fast-auth-v1\";\nlet history=[];let busy=false;\ntry{history=JSON.parse(localStorage.getItem(KEY)||\"[]\");if(!Array.isArray(history))history=[]}catch(e){history=[]}\nfunction save(){try{localStorage.setItem(KEY,JSON.stringify(history.slice(-40)))}catch(e){}}\nfunction render(){\n const box=$(\"messages\"), welcome=$(\"welcome\");\n box.innerHTML=\"\";\n if(!history.length){box.classList.add(\"hidden\");welcome.classList.remove(\"hidden\");return}\n welcome.classList.add(\"hidden\");box.classList.remove(\"hidden\");\n history.forEach(m=>{const row=document.createElement(\"div\");row.className=\"msg \"+m.role;const av=document.createElement(\"div\");av.className=\"avatar\";av.textContent=m.role===\"user\"?\"Y\":\"✦\";const wrap=document.createElement(\"div\");wrap.className=\"bubble\";const who=document.createElement(\"div\");who.className=\"who\";who.textContent=m.role===\"user\"?\"YOU\":\"ARENA\";const body=document.createElement(\"div\");body.textContent=m.content;wrap.append(who,body);row.append(av,wrap);box.append(row)});\n window.scrollTo(0,document.body.scrollHeight);\n}\nfunction status(s){$(\"status\").textContent=s}\nasync function send(){\n if(busy)return;const input=$(\"prompt\"),text=input.value.trim();if(!text)return;\n const access=localStorage.getItem(AUTH)||\"\";\n if(!access){const code=prompt(\"Enter your private Arena access code (configured by you in Cloudflare):\");if(!code)return;localStorage.setItem(AUTH,code)}\n history.push({role:\"user\",content:text});input.value=\"\";save();render();busy=true;$(\"send\").disabled=true;status(\"Connecting to NVIDIA…\");\n const assistant={role:\"assistant\",content:\"\"};history.push(assistant);render();\n const body=document.createElement(\"div\");const last=$(\"messages\").lastElementChild;if(last){const b=last.querySelector(\".bubble\");body.className=\"streaming\";b.append(body, Object.assign(document.createElement(\"span\"),{className:\"cursor\"}))}\n try{\n  const response=await fetch(\"/api/chat\",{method:\"POST\",headers:{\"content-type\":\"application/json\",\"x-arena-access\":localStorage.getItem(AUTH)||\"\"},body:JSON.stringify({model:$(\"model\").value,messages:history.slice(0,-1).slice(-20).map(m=>({role:m.role,content:m.content})),max_tokens:700})});\n  if(response.status===401){localStorage.removeItem(AUTH);throw new Error(\"Access code incorrect. Send again to re-enter it.\")}\n  if(!response.ok){let msg=\"NVIDIA request failed (\"+response.status+\")\";try{const j=await response.json();msg=j.error||msg}catch(e){}throw new Error(msg)}\n  if(!response.body)throw new Error(\"Streaming is unavailable in this browser.\");\n  const reader=response.body.getReader(),decoder=new TextDecoder();let buffer=\"\";\n  status(\"Arena is thinking · streaming live\");\n  while(true){const part=await reader.read();if(part.done)break;buffer+=decoder.decode(part.value,{stream:true});const lines=buffer.split(\"\\n\");buffer=lines.pop()||\"\";for(const line of lines){if(!line.startsWith(\"data:\"))continue;const data=line.slice(5).trim();if(data===\"[DONE]\")continue;try{const packet=JSON.parse(data);const delta=packet.choices&&packet.choices[0]&&packet.choices[0].delta&&packet.choices[0].delta.content;if(typeof delta===\"string\"){assistant.content+=delta;body.textContent=assistant.content;window.scrollTo(0,document.body.scrollHeight)}}catch(e){}}}\n  status(\"Reply complete\");save();\n }catch(err){assistant.content=assistant.content||(\"⚠ \"+err.message);body.textContent=assistant.content;status(\"Could not complete · \"+err.message);save()}\n finally{const cursor=document.querySelector(\".cursor\");if(cursor)cursor.remove();busy=false;$(\"send\").disabled=false;save();render();input.focus()}\n}\n$(\"send\").addEventListener(\"click\",send);\n$(\"prompt\").addEventListener(\"keydown\",e=>{if(e.key===\"Enter\"&&!e.shiftKey){e.preventDefault();send()}});\n$(\"new\").addEventListener(\"click\",()=>{if(busy)return;history=[];save();render();status(\"New conversation\")});\ndocument.querySelectorAll(\".chip\").forEach(b=>b.addEventListener(\"click\",()=>{$(\"prompt\").value=b.textContent;$(\"prompt\").focus()}));\nrender();\n</script></body></html>";

const DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b";
const ALLOWED_MODELS = new Set([
  "nvidia/nemotron-3.5-lightning-30b-a3b",
  "nvidia/nemotron-3-nano-30b-a3b"
]);

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" }
  });
}

async function sameSecret(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) return false;
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(a)),
    crypto.subtle.digest("SHA-256", enc.encode(b))
  ]);
  const xa = new Uint8Array(x), ya = new Uint8Array(y);
  let diff = 0;
  for (let i = 0; i < xa.length; i++) diff |= xa[i] ^ ya[i];
  return diff === 0;
}


async function telegramApi(env, method, payload) {
  if (!env.TELEGRAM_BOT_TOKEN) throw new Error("Telegram bot is not configured.");
  const response = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/" + method, {
    method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(payload)
  });
  const result = await response.json();
  if (!response.ok || !result.ok) throw new Error("Telegram " + method + " failed: " + (result.description || response.status));
  return result.result;
}
async function telegramSend(env, chatId, text, threadId = null) {
  const payload = { chat_id: chatId, text: String(text).slice(0, 4000), disable_web_page_preview: true };
  if (Number.isSafeInteger(threadId) && threadId > 0) payload.message_thread_id = threadId;
  return telegramApi(env, "sendMessage", payload);
}
const ARENA_TOPICS = [
  ["fast_chat","Fast Chat"],["team","Full Research Team"],
  ["mission_control","Mission Control"],["first_principles","First Principles Team"],
  ["engineering","Engineering Team"],["operations","Operations Team"],
  ["test_reliability","Test & Reliability Team"],["adversarial","Adversarial Team"],
  ["mission_commander","Mission Commander"],["chief_engineer","Chief Engineer"],
  ["requirements_challenger","Requirements Challenger"],["first_principles_engineer","First-Principles Engineer"],
  ["science_intelligence","Science Intelligence"],["mechanism_engineer","Mechanism Engineer"],
  ["systems_architect","Systems Architect"],["solution_designer","Solution Designer"],
  ["process_engineer","Process Engineer"],["test_engineer","Test Engineer"],
  ["verification_engineer","Verification Engineer"],["red_team","Red Team"],
  ["integration_synthesizer","Integration Synthesizer"]
];
async function setupPrivateTopics(env, chatId) {
  // Bot API 10.5 lets the bot owner enable private-chat topics through the Bot API.
  await telegramApi(env, "setMySettings", {
    has_topics_enabled: true,
    allows_users_to_create_topics: false,
    has_topic_sidebar: true
  });
  const me = await telegramApi(env, "getMe", {});
  if (!me.has_topics_enabled) {
    return { enabled: false, message: "Private topics are not enabled for this bot yet. Open @BotFather → select this bot → Bot Settings → Threads/Topics → enable topic mode, then send /setup_topics again." };
  }
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS arena_topics (chat_id TEXT NOT NULL, slug TEXT NOT NULL, thread_id INTEGER NOT NULL, name TEXT NOT NULL, PRIMARY KEY(chat_id, slug), UNIQUE(chat_id, thread_id))").run();
  const links = [];
  for (const [slug, name] of ARENA_TOPICS) {
    let row = await env.DB.prepare("SELECT thread_id FROM arena_topics WHERE chat_id=? AND slug=?").bind(String(chatId), slug).first();
    if (!row) {
      const topic = await telegramApi(env, "createForumTopic", { chat_id: chatId, name });
      const threadId = topic.message_thread_id;
      await env.DB.prepare("INSERT OR IGNORE INTO arena_topics(chat_id,slug,thread_id,name) VALUES(?,?,?,?)").bind(String(chatId), slug, threadId, name).run();
      row = { thread_id: threadId };
    }
    links.push({ slug, name, thread_id: row.thread_id });
  }
  return { enabled: true, topics: links, username: me.username || "" };
}

async function triggerTelegramRunner(env) {
  if (!env.ARENA_GITHUB_TOKEN) return { ok: false, reason: "missing_token" };
  const endpoint = "https://api.github.com/repos/varmaabhi47-alt/nvidia-agent-arena/actions/workflows/telegram-agent.yml/dispatches";
  let last = { ok: false, reason: "unknown" };
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: {
          "Accept": "application/vnd.github+json",
          "Authorization": "Bearer " + env.ARENA_GITHUB_TOKEN,
          "X-GitHub-Api-Version": "2022-11-28",
          "Content-Type": "application/json",
          "User-Agent": "NVIDIA-Agent-Arena-Telegram"
        },
        body: JSON.stringify({ ref: env.ARENA_RUNNER_REF || "main", inputs: { register_webhook: "false" } })
      });
      if (response.status === 204) return { ok: true, status: 204 };
      const detail = (await response.text()).slice(0, 500);
      last = { ok: false, status: response.status, detail };
      if (response.status !== 429 && response.status < 500) break;
    } catch (error) {
      last = { ok: false, reason: error && error.name ? error.name : "network_error" };
    }
  }
  return last;
}

function isResearchMission(text) {
  const t = String(text || "").trim();
  if (/^@(team|mission_commander|chief_engineer|requirements_challenger|first_principles_engineer|science_intelligence|mechanism_engineer|systems_architect|solution_designer|process_engineer|test_engineer|verification_engineer|red_team|integration_synthesizer|mission_control|first_principles|engineering|operations|test_reliability|adversarial)\b/i.test(t)) return true;
  return /\b(research|investigate|deep dive|literature review|systematic review|build|create|design|implement|debug|fix|develop|architect|experiment|benchmark|audit|analy[sz]e|compare|evaluate|discover|solve|find sources|scan|scrape|deploy|refactor|write code|make an agent|make a system)\b/i.test(t)
    || t.length > 650
    || /\b(step[- ]by[- ]step plan|full project|complete project|end[- ]to[- ]end)\b/i.test(t);
}

async function telegramFastReply(env, chatId, userText, threadId = null) {
  if (!env.NVIDIA_API_KEY) {
    await telegramSend(env, chatId, "Fast chat is not configured right now. Please try again later.", threadId);
    return;
  }
  const model = env.CHAT_MODEL || DEFAULT_MODEL;
  const messages = [
    { role: "system", content: "You are Agent Arena's fast conversational agent. Answer ordinary questions, greetings, explanations and brainstorming directly and quickly. Do not pretend to have launched the research team, searched sources, run code, or verified anything. If the user asks for a substantial research, engineering, investigation, implementation or multi-step task, briefly tell them to resend it prefixed with @team to launch the full research mission." },
    { role: "user", content: userText }
  ];
  let lastFailure = null;
  for (let attempt = 1; attempt <= 2; attempt++) {
    let response;
    try {
      response = await fetch("https://integrate.api.nvidia.com/v1/chat/completions", {
        method: "POST",
        headers: { "Authorization": "Bearer " + env.NVIDIA_API_KEY, "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify({ model, messages, max_tokens: 700, temperature: 0.35, stream: false })
      });
    } catch (error) {
      lastFailure = { kind: "network_error", message: String(error && error.message || error).slice(0, 180) };
      console.error("ARENA_FASTCHAT_DIAG", JSON.stringify({ attempt, model, ...lastFailure }));
      if (attempt < 2) continue;
      await telegramSend(env, chatId, "Fast chat couldn't connect to NVIDIA after one retry. Please try again shortly.", threadId);
      return;
    }

    const requestId = response.headers.get("request-id") || response.headers.get("x-request-id") || "";
    const contentType = response.headers.get("content-type") || "";
    let raw = "";
    try { raw = await response.text(); } catch (error) {
      lastFailure = { kind: "body_read_error", status: response.status, requestId, message: String(error && error.message || error).slice(0, 160) };
    }
    let data = null;
    try { data = raw ? JSON.parse(raw) : null; } catch {}
    const choice = data && Array.isArray(data.choices) ? data.choices[0] : null;
    const message = choice && choice.message;
    let answer = message && message.content;
    if (Array.isArray(answer)) {
      answer = answer.map(part => typeof part === "string" ? part : (part && (part.text || part.content)) || "").join("\\n");
    }
    if (typeof answer !== "string" || !answer.trim()) {
      answer = choice && typeof choice.text === "string" ? choice.text : "";
    }
    const providerError = data && data.error;
    const diagnostic = {
      attempt, model, status: response.status, ok: response.ok, contentType,
      requestId: String((data && (data.id || data.request_id)) || requestId || "").slice(0, 80),
      hasChoices: Boolean(data && Array.isArray(data.choices)),
      choiceCount: data && Array.isArray(data.choices) ? data.choices.length : 0,
      finishReason: choice && choice.finish_reason || null,
      contentTypeShape: Array.isArray(message && message.content) ? "array" : typeof (message && message.content),
      hasLegacyText: Boolean(choice && typeof choice.text === "string" && choice.text.trim()),
      providerError: providerError ? String(providerError.message || providerError.type || "provider_error").slice(0, 180) : null,
      bodyLength: raw.length
    };
    console.log("ARENA_FASTCHAT_DIAG", JSON.stringify(diagnostic));

    if (response.ok && typeof answer === "string" && answer.trim()) {
      await telegramSend(env, chatId, answer.trim(), threadId);
      return;
    }

    lastFailure = {
      kind: !response.ok ? "upstream_http_error" : (!data ? "invalid_json" : "empty_completion"),
      status: response.status,
      requestId: diagnostic.requestId,
      finishReason: diagnostic.finishReason,
      providerError: diagnostic.providerError
    };
    // Retry only transient upstream failures or empty/invalid completions; do not retry auth or bad-request errors.
    const retryable = response.status === 429 || response.status >= 500 || response.ok;
    if (attempt < 2 && retryable) continue;

    if (!response.ok) {
      const safeDetail = providerError ? String(providerError.message || providerError.type || "Provider error").slice(0, 180) : "Upstream request failed.";
      await telegramSend(env, chatId, "Fast chat couldn't complete (NVIDIA HTTP " + response.status + "). " + safeDetail + (diagnostic.requestId ? " Request: " + diagnostic.requestId : ""), threadId);
    } else {
      await telegramSend(env, chatId, "NVIDIA returned an empty or unreadable completion after one retry. " +
        (diagnostic.requestId ? "Request: " + diagnostic.requestId + ". " : "") +
        "The failure details have been logged without storing your message or response.", threadId);
    }
    return;
  }
  console.error("ARENA_FASTCHAT_FINAL_FAILURE", JSON.stringify(lastFailure || { kind: "unknown" }));
  await telegramSend(env, chatId, "Fast chat failed after one retry. Please try again shortly.", threadId);
}

async function telegramWebhook(request, env) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_WEBHOOK_SECRET) {
    return json({ error: "Telegram bot token and webhook secret are not configured." }, 503);
  }
  if (!await sameSecret(request.headers.get("X-Telegram-Bot-Api-Secret-Token"), env.TELEGRAM_WEBHOOK_SECRET)) {
    return json({ error: "Unauthorized" }, 403);
  }
  let update;
  try { update = await request.json(); } catch { return json({ ok: true }); }
  const message = update && update.message;
  if (!message || !message.chat || !message.from || typeof message.text !== "string") return json({ ok: true });
  if (message.chat.type !== "private") return json({ ok: true });
  const userId = String(message.from.id);
  const text = message.text.trim();
  const threadId = message.is_topic_message && Number.isSafeInteger(message.message_thread_id) ? message.message_thread_id : null;
  if (!text) return json({ ok: true });
  if (text === "/whoami") {
    try { await telegramSend(env, message.chat.id, "Your Telegram user ID: " + userId + "\nAdd this number to TELEGRAM_ALLOWED_USER_IDS in your Cloudflare Worker settings."); } catch {}
    return json({ ok: true });
  }
  const allowed = (env.TELEGRAM_ALLOWED_USER_IDS || "").split(",").map(x => x.trim()).filter(Boolean);
  if (!allowed.includes(userId)) {
    try { await telegramSend(env, message.chat.id, allowed.length ? "This Arena bot is private. Your Telegram account is not on its access list." : "The bot owner still needs to finish the private access setup. Send /whoami to retrieve your Telegram user ID."); } catch {}
    return json({ ok: true });
  }
  if (!env.DB || !env.TELEGRAM_INTERNAL_SECRET) {
    try { await telegramSend(env, message.chat.id, "Telegram is authenticated, but the Arena bridge is not fully configured yet."); } catch {}
    return json({ ok: true });
  }
  // Keep ordinary greetings out of the research pipeline; they are not research missions.
  if (/^(?:hi|hello|hey|hiya|howdy|good morning|good afternoon|good evening|thanks|thank you)[!.? ]*$/i.test(text)) {
    try { await telegramSend(env, message.chat.id, "Hey! Arena is online. Send me a concrete research, engineering, or analysis task and I’ll run the full multi-agent team."); } catch {}
    return json({ ok: true, conversational: true });
  }
  if (/^\/(?:start|help)(?:@\w+)?$/i.test(text.trim())) {
    try { await telegramSend(env, message.chat.id, "NVIDIA Agent Arena is connected.\n\n/setup_topics creates separate private conversations for Fast Chat, all agents, and each team (enable Topics for the bot in @BotFather first).\n\nInside a topic, messages go to that agent/team. Prefix a message with @team to launch a full mission. Missions are queued one at a time; max 16 NVIDIA calls."); } catch {}
    return json({ ok: true });
  }
  if (/^\/setup_topics(?:@\w+)?$/i.test(text)) {
    if (!allowed.includes(userId)) {
      try { await telegramSend(env, message.chat.id, "This Arena bot is private."); } catch {}
      return json({ ok: true });
    }
    try {
      const setup = await setupPrivateTopics(env, message.chat.id);
      if (!setup.enabled) await telegramSend(env, message.chat.id, setup.message);
      else {
        const lines = setup.topics.map(t => t.name + ": https://t.me/" + setup.username + "/" + t.thread_id);
        await telegramSend(env, message.chat.id, "Arena topics created. Open a topic to talk directly to that agent or team.\n\n" + lines.join("\n"));
      }
    } catch (e) {
      try { await telegramSend(env, message.chat.id, "Topic setup failed: " + String(e.message || e).slice(0, 500)); } catch {}
    }
    return json({ ok: true, setup_topics: true });
  }
  if (text.length > 5000) {
    try { await telegramSend(env, message.chat.id, "Please keep each mission under 5,000 characters."); } catch {}
    return json({ ok: true });
  }
  let routedText = text;
  let topicSlug = null;
  if (threadId !== null) {
    const topic = await env.DB.prepare("SELECT slug FROM arena_topics WHERE chat_id=? AND thread_id=?").bind(String(message.chat.id), threadId).first();
    if (!topic) {
      try { await telegramSend(env, message.chat.id, "This topic is not registered with Arena. Run /setup_topics in the main chat."); } catch {}
      return json({ ok: true, unknown_topic: true });
    }
    topicSlug = topic.slug;
    if (topicSlug === "fast_chat" && !/^@team\b/i.test(text)) {
      try { await telegramFastReply(env, message.chat.id, text, threadId); } catch { try { await telegramSend(env, message.chat.id, "Fast chat failed. Please retry, or prefix a substantial task with @team.", threadId); } catch {} }
      return json({ ok: true, mode: "fast_chat" });
    }
    if (topicSlug !== "team") routedText = "@" + topicSlug + " " + text;
    else if (!/^@team\b/i.test(text)) routedText = "@team " + text;
  }
  if (!isResearchMission(routedText)) {
    try { await telegramFastReply(env, message.chat.id, text, threadId); }
    catch { try { await telegramSend(env, message.chat.id, "Fast chat failed unexpectedly. Please retry, or prefix a substantial task with @team.", threadId); } catch {} }
    return json({ ok: true, mode: "fast_chat" });
  }
  if (!env.DB) return json({ error: "Cloudflare D1 binding DB is missing." }, 503);
  const now = Date.now();
  await env.DB.prepare("DELETE FROM telegram_jobs WHERE created_at < ? AND status IN ('completed','failed')").bind(now - 7 * 24 * 60 * 60 * 1000).run();
  await env.DB.prepare("DELETE FROM agent_mission_checkpoint_history WHERE created_at < ?").bind(now - 7 * 24 * 60 * 60 * 1000).run();
  // Running jobs are reclaimed only after their renewable lease expires.
  // A stale worker is fenced by its old lease token and cannot commit progress.
  const active = await env.DB.prepare("SELECT job_id, status FROM telegram_jobs WHERE status IN ('queued','running') ORDER BY created_at ASC LIMIT 1").first();
  if (active) {
    if (active.status === "queued") {
      const trigger = await triggerTelegramRunner(env);
      try {
        await telegramSend(env, message.chat.id, trigger.ok
          ? "Your message arrived. A previous mission is already queued; I've triggered the Arena runner to process it."
          : "A previous mission is already queued. I tried to start the runner, but GitHub returned " + (trigger.status || trigger.reason) + ". Your queued mission is preserved.", threadId);
      } catch {}
    } else {
      try { await telegramSend(env, message.chat.id, "Arena is currently running another mission. Please wait for its reply before sending another.", threadId); } catch {}
    }
    return json({ ok: true, existing_job: active.job_id, status: active.status });
  }
  const jobId = crypto.randomUUID();
  const updateId = Number.isSafeInteger(update.update_id) ? update.update_id : null;
  try {
    const inserted = await env.DB.prepare(
      "INSERT INTO telegram_jobs (job_id, update_id, chat_id, user_id, task, status, created_at) " +
      "SELECT ?, ?, ?, ?, ?, 'queued', ? WHERE (SELECT COUNT(*) FROM telegram_jobs WHERE status IN ('queued','running')) = 0"
    ).bind(jobId, updateId, String(message.chat.id), userId, routedText, Date.now()).run();
    if (!inserted.meta || inserted.meta.changes !== 1) {
      await telegramSend(env, message.chat.id, "Arena is busy with another mission. Please try again when its current mission finishes.", threadId);
      return json({ ok: true });
    }
  } catch (error) {
    // Telegram may redeliver an update. Treat duplicate update IDs as already accepted.
    if (updateId !== null && /unique|constraint/i.test(String(error))) return json({ ok: true });
    try { await telegramSend(env, message.chat.id, "I couldn't queue that mission. Please try again shortly."); } catch {}
    return json({ ok: true });
  }
  // Keep the originating topic so the completed mission replies in the same conversation.
  await env.DB.prepare("CREATE TABLE IF NOT EXISTS arena_job_topics (job_id TEXT PRIMARY KEY, thread_id INTEGER)").run();
  await env.DB.prepare("INSERT OR REPLACE INTO arena_job_topics(job_id,thread_id) VALUES(?,?)").bind(jobId, threadId).run();
  // Trigger the full GitHub Actions runner immediately and report actionable failures.
  const trigger = await triggerTelegramRunner(env);
  await env.DB.prepare("UPDATE telegram_jobs SET dispatch_requested_at=?,last_error=? WHERE job_id=?")
    .bind(trigger.ok ? Date.now() : Date.now() - 4 * 60 * 1000,
          trigger.ok ? null : JSON.stringify(trigger).slice(0, 400), jobId).run();
  try {
    await telegramSend(env, message.chat.id, trigger.ok
      ? "Mission accepted. I've triggered the full Arena runner now."
      : "Mission safely queued, but GitHub Actions could not be triggered (HTTP " + (trigger.status || trigger.reason) + "). The task is preserved; check the Arena GitHub Actions permissions/ARENA_GITHUB_TOKEN.", threadId);
  } catch {}
  return json({ ok: true, dispatched: trigger.ok, trigger_status: trigger.status || null, trigger_reason: trigger.reason || null });
}

async function deliverTelegramWithRetry(env, jobId, channel, send) {
  let lastError = null;
  for (let attempt = 1; attempt <= 4; attempt++) {
    const started = Date.now();
    try {
      const result = await send();
      await env.DB.prepare("INSERT INTO telegram_delivery_attempts(attempt_id,job_id,channel,attempt_number,outcome,error,latency_ms,created_at) VALUES(?,?,?,?,'delivered',NULL,?,?)")
        .bind(crypto.randomUUID(), jobId, channel, attempt, Date.now() - started, Date.now()).run();
      return result;
    } catch (error) {
      lastError = String(error && error.message || error).slice(0, 240);
      await env.DB.prepare("INSERT INTO telegram_delivery_attempts(attempt_id,job_id,channel,attempt_number,outcome,error,latency_ms,created_at) VALUES(?,?,?,?,'failed',?,?,?)")
        .bind(crypto.randomUUID(), jobId, channel, attempt, lastError, Date.now() - started, Date.now()).run();
      if (attempt < 4) await new Promise(resolve => setTimeout(resolve, 350 * (2 ** (attempt - 1))));
    }
  }
  throw new Error("Telegram delivery exhausted retries: " + (lastError || "unknown"));
}

async function telegramInternal(request, env, url) {
  if (!env.TELEGRAM_INTERNAL_SECRET || !await sameSecret(request.headers.get("Authorization") || "", "Bearer " + env.TELEGRAM_INTERNAL_SECRET)) {
    return json({ error: "Unauthorized" }, 401);
  }
  if (!env.DB) return json({ error: "D1 is not configured." }, 503);
  if (request.method === "POST" && url.pathname === "/internal/telegram/register") {
    if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_WEBHOOK_SECRET) return json({ error: "Telegram bot token and webhook secret are required." }, 503);
    const webhookUrl = new URL("/telegram/webhook", url.origin).toString();
    const response = await fetch("https://api.telegram.org/bot" + env.TELEGRAM_BOT_TOKEN + "/setWebhook", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: webhookUrl, secret_token: env.TELEGRAM_WEBHOOK_SECRET, allowed_updates: ["message"], drop_pending_updates: false })
    });
    const result = await response.json();
    if (!response.ok || !result.ok) return json({ error: "Telegram rejected webhook registration.", details: result.description || response.status }, 502);
    return json({ ok: true, webhook: webhookUrl, description: result.description || "Webhook registered." });
  }
  if (request.method === "GET" && url.pathname === "/internal/telegram/next") {
    const now = Date.now();
    const leaseMs = 120000;
    const owner = (request.headers.get("X-Arena-Runner") || "github-actions").slice(0, 120);
    await env.DB.prepare("UPDATE telegram_jobs SET status='failed',finished_at=?,last_error=COALESCE(last_error,'Lease expired after maximum attempts'),lease_token=NULL,lease_expires_at=NULL WHERE status='running' AND lease_expires_at<=? AND attempt_count>=max_attempts").bind(now, now).run();
    const token = crypto.randomUUID();
    const row = await env.DB.prepare(
      "UPDATE telegram_jobs SET status='running',lease_owner=?,lease_token=?,lease_expires_at=?,heartbeat_at=?,attempt_count=attempt_count+1,last_error=NULL " +
      "WHERE job_id=(SELECT job_id FROM telegram_jobs WHERE (status='queued' OR (status='running' AND lease_expires_at<=?)) AND attempt_count<max_attempts ORDER BY created_at ASC LIMIT 1) " +
      "AND (status='queued' OR (status='running' AND lease_expires_at<=?)) RETURNING job_id,task,checkpoint_json,checkpoint_version,attempt_count,max_attempts,lease_expires_at"
    ).bind(owner, token, now + leaseMs, now, now, now).first();
    if (!row) return json({ job_id: null });
    let checkpoint = null;
    if (row.checkpoint_json) {
      try { checkpoint = JSON.parse(row.checkpoint_json); }
      catch { return json({ error: "Stored mission checkpoint is corrupt; job was not resumed." }, 500); }
    }
    return json({ job_id: row.job_id, task: row.task, lease_token: token, lease_expires_at: row.lease_expires_at,
      checkpoint, checkpoint_version: row.checkpoint_version, attempt_count: row.attempt_count, max_attempts: row.max_attempts,
      resumed: Boolean(checkpoint) });
  }
  if (request.method === "POST" && url.pathname === "/internal/telegram/heartbeat") {
    let body; try { body = await request.json(); } catch { return json({ error: "Invalid JSON." }, 400); }
    const jobId = String(body.job_id || ""), token = String(body.lease_token || ""), now = Date.now();
    if (!/^[0-9a-f-]{36}$/i.test(jobId) || !/^[0-9a-f-]{36}$/i.test(token)) return json({ error: "Invalid lease receipt." }, 400);
    const result = await env.DB.prepare("UPDATE telegram_jobs SET heartbeat_at=?,lease_expires_at=? WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?")
      .bind(now, now + 120000, jobId, token, now).run();
    if (!result.meta || result.meta.changes !== 1) return json({ error: "Lease lost or expired.", lease_lost: true }, 409);
    return json({ ok: true, lease_expires_at: now + 120000 });
  }
  if (request.method === "POST" && url.pathname === "/internal/telegram/checkpoint") {
    let body; try { body = await request.json(); } catch { return json({ error: "Invalid JSON." }, 400); }
    const jobId = String(body.job_id || ""), token = String(body.lease_token || "");
    const state = body.checkpoint;
    const stage = typeof body.stage === "string" ? body.stage.slice(0, 80) : "turn";
    if (!/^[0-9a-f-]{36}$/i.test(jobId) || !/^[0-9a-f-]{36}$/i.test(token) || !state || typeof state !== "object" || Array.isArray(state)) return json({ error: "Invalid checkpoint." }, 400);
    const serialized = JSON.stringify(state);
    if (serialized.length > 350000) return json({ error: "Checkpoint exceeds 350 KB limit." }, 413);
    const now = Date.now();
    const updated = await env.DB.prepare("UPDATE telegram_jobs SET checkpoint_json=?,checkpoint_version=checkpoint_version+1,checkpoint_updated_at=? WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>? RETURNING checkpoint_version")
      .bind(serialized, now, jobId, token, now).first();
    if (!updated) return json({ error: "Lease lost; checkpoint rejected.", lease_lost: true }, 409);
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(serialized));
    const stateHash = Array.from(new Uint8Array(digest)).map(x => x.toString(16).padStart(2, "0")).join("");
    await env.DB.prepare("INSERT INTO agent_mission_checkpoint_history(job_id,checkpoint_version,stage,state_hash,created_at) VALUES(?,?,?,?,?)")
      .bind(jobId, updated.checkpoint_version, stage, stateHash, now).run();
    return json({ ok: true, checkpoint_version: updated.checkpoint_version });
  }
  if (request.method === "POST" && url.pathname === "/internal/telegram/release") {
    let body; try { body = await request.json(); } catch { return json({ error: "Invalid JSON." }, 400); }
    const jobId = String(body.job_id || ""), token = String(body.lease_token || "");
    const error = typeof body.error === "string" ? body.error.slice(0, 500) : "Runner released mission for recovery.";
    const now = Date.now();
    const result = await env.DB.prepare("UPDATE telegram_jobs SET lease_expires_at=?,last_error=? WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?")
      .bind(now, error, jobId, token, now).run();
    if (!result.meta || result.meta.changes !== 1) return json({ error: "Lease lost; release rejected." }, 409);
    return json({ ok: true, reclaimable: true });
  }
  if (request.method === "GET" && url.pathname === "/internal/telegram/job") {
    return json({ error: "Direct job claims are disabled; use the leased /internal/telegram/next endpoint." }, 410);
  }
  if (request.method === "POST" && url.pathname === "/internal/telegram/progress") {
    let body;
    try { body = await request.json(); } catch { return json({ error: "Invalid JSON." }, 400); }
    const jobId = String(body.job_id || "");
    const leaseToken = String(body.lease_token || "");
    const agent = typeof body.agent === "string" ? body.agent.slice(0, 80) : "Agent";
    const message = typeof body.text === "string" ? body.text.trim() : "";
    if (!/^[0-9a-f-]{36}$/i.test(jobId) || !message) return json({ error: "Invalid progress event." }, 400);
    const row = await env.DB.prepare("SELECT chat_id, status, lease_token, lease_expires_at FROM telegram_jobs WHERE job_id=?").bind(jobId).first();
    if (!row || row.status !== "running" || row.lease_token !== leaseToken || Number(row.lease_expires_at || 0) <= Date.now()) return json({ error: "Job lease is not owned by this runner." }, 409);
    try {
      const topic = await env.DB.prepare("SELECT thread_id FROM arena_job_topics WHERE job_id=?").bind(jobId).first();
      await deliverTelegramWithRetry(env, jobId, "progress", () =>
        telegramSend(env, row.chat_id, "🧪 " + agent.replace(/_/g, " ").toUpperCase() + "\n\n" + message, topic && topic.thread_id)
      );
      return json({ ok: true, attempts_recorded: true });
    } catch (error) {
      return json({ error: "Telegram progress delivery failed." }, 502);
    }
  }
  if (request.method === "POST" && url.pathname === "/internal/telegram/reply") {
    let body;
    try { body = await request.json(); } catch { return json({ error: "Invalid JSON." }, 400); }
    const jobId = String(body.job_id || "");
    const leaseToken = String(body.lease_token || "");
    const reply = typeof body.text === "string" ? body.text : "";
    if (!/^[0-9a-f-]{36}$/i.test(jobId) || !reply) return json({ error: "Invalid reply." }, 400);
    const row = await env.DB.prepare("SELECT chat_id, status, lease_token, lease_expires_at FROM telegram_jobs WHERE job_id=?").bind(jobId).first();
    if (!row || row.status !== "running" || row.lease_token !== leaseToken || Number(row.lease_expires_at || 0) <= Date.now()) return json({ error: "Job lease is not owned by this runner." }, 409);
    try {
      const topic = await env.DB.prepare("SELECT thread_id FROM arena_job_topics WHERE job_id=?").bind(jobId).first();
      const agentJob = await env.DB.prepare("SELECT agent_slug FROM agent_job_meta WHERE job_id=?").bind(jobId).first();
      if (agentJob && agentJob.agent_slug) {
        await deliverTelegramWithRetry(env, jobId, "final", () =>
          sendAgentMessage(env, agentJob.agent_slug, row.chat_id, reply)
        );
        await env.DB.prepare("UPDATE agent_presence SET status='idle', updated_at=? WHERE agent_id IN (SELECT from_agent FROM agent_messages WHERE job_id=? UNION SELECT to_agent FROM agent_messages WHERE job_id=? AND to_agent IS NOT NULL)").bind(Date.now(), jobId, jobId).run();
        await env.DB.prepare("INSERT OR REPLACE INTO agent_presence(agent_id,status,updated_at) VALUES(?,'idle',?)").bind(agentJob.agent_slug, Date.now()).run();
      } else {
        await deliverTelegramWithRetry(env, jobId, "final", () =>
          telegramSend(env, row.chat_id, reply, topic && topic.thread_id)
        );
      }
      const completed = await env.DB.prepare("UPDATE telegram_jobs SET status='completed',finished_at=?,lease_token=NULL,lease_expires_at=NULL,lease_owner=NULL WHERE job_id=? AND status='running' AND lease_token=? AND lease_expires_at>?")
        .bind(Date.now(), jobId, leaseToken, Date.now()).run();
      if (!completed.meta || completed.meta.changes !== 1) return json({ error: "Lease lost before completion was committed." }, 409);
      return json({ ok: true });
    } catch (error) {
      // Keep the job running so the GitHub runner can retry the same final reply.
      // Delivery attempts are retained in D1 for diagnosis and manual replay.
      return json({ error: "Telegram delivery failed after bounded retries.", detail: String(error && error.message || error).slice(0, 180), retryable: true }, 502);
    }
  }
  return json({ error: "Not found" }, 404);
}

export default {
  async scheduled(controller, env, ctx) {
    if (!env.DB || !env.ARENA_GITHUB_TOKEN) return;
    const now = Date.now();
    const due = await env.DB.prepare(
      "SELECT job_id FROM telegram_jobs WHERE status='queued' OR (status='running' AND lease_expires_at<=?) ORDER BY created_at ASC LIMIT 1"
    ).bind(now).first();
    if (!due) return;
    const marked = await env.DB.prepare(
      "UPDATE telegram_jobs SET dispatch_requested_at=? WHERE job_id=? AND (dispatch_requested_at IS NULL OR dispatch_requested_at<=?) RETURNING job_id"
    ).bind(now, due.job_id, now - 4 * 60 * 1000).first();
    if (!marked) return;
    const result = await triggerTelegramRunner(env);
    if (!result.ok) {
      await env.DB.prepare("UPDATE telegram_jobs SET dispatch_requested_at=?,last_error=? WHERE job_id=?")
        .bind(now - 4 * 60 * 1000, JSON.stringify(result).slice(0, 400), due.job_id).run();
      console.log("Mission recovery dispatch failed", due.job_id, result);
    } else {
      console.log("Mission recovery runner dispatched", due.job_id);
    }
  },
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const agentWebhookMatch = url.pathname.match(/^\/telegram\/agent\/([a-z_]+)$/);
    if (agentWebhookMatch && request.method === "POST") return handleAgentWebhook(request, env, agentWebhookMatch[1], ctx);
    if (url.pathname.startsWith("/internal/agents/")) return handleAgentInternal(request, env, url);
    if (url.pathname === "/telegram/webhook" && request.method === "POST") return telegramWebhook(request, env);
    if (url.pathname.startsWith("/internal/telegram/")) return telegramInternal(request, env, url);
    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "nvidia-agent-arena-fast-chat", configured: Boolean(env.NVIDIA_API_KEY && env.ARENA_ACCESS_CODE), model: env.CHAT_MODEL || DEFAULT_MODEL });
    }
    if (request.method === "GET" && (url.pathname === "/" || url.pathname === "/index.html")) {
      return new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" } });
    }
    if (url.pathname !== "/api/chat" || request.method !== "POST") {
      return json({ error: "Not found" }, 404);
    }
    const origin = request.headers.get("Origin");
    if (origin && origin !== url.origin) return json({ error: "Cross-origin requests are not allowed." }, 403);
    if (!env.NVIDIA_API_KEY || !env.ARENA_ACCESS_CODE) {
      return json({ error: "Chat is not configured yet. Add NVIDIA_API_KEY and ARENA_ACCESS_CODE as Worker secrets in Cloudflare." }, 503);
    }
    if (!await sameSecret(request.headers.get("x-arena-access"), env.ARENA_ACCESS_CODE)) {
      return json({ error: "Access code required or incorrect." }, 401);
    }
    const length = Number(request.headers.get("content-length") || 0);
    if (length > 50000) return json({ error: "Request is too large." }, 413);
    let input;
    try { input = await request.json(); } catch { return json({ error: "Invalid JSON request." }, 400); }
    const model = ALLOWED_MODELS.has(input.model) ? input.model : (env.CHAT_MODEL || DEFAULT_MODEL);
    const messages = Array.isArray(input.messages) ? input.messages.slice(-20) : [];
    if (!messages.length || messages.some(m => !m || !["user", "assistant"].includes(m.role) || typeof m.content !== "string" || m.content.length > 12000)) {
      return json({ error: "Messages must contain user/assistant text only, with each message under 12,000 characters." }, 400);
    }
    const payload = {
      model,
      messages: [{ role: "system", content: "You are Agent Arena, a fast, thoughtful research companion. Be direct, conversational, and useful. For scientific claims, distinguish established evidence from hypotheses and never invent citations, experiments, or results. When asked for deep multi-disciplinary research, explain that the separate 13-agent Research Chat is available." }, ...messages],
      max_tokens: Math.min(Math.max(Number(input.max_tokens) || 700, 64), 1200),
      temperature: 0.35,
      stream: true
    };
    let upstream;
    try {
      upstream = await fetch("https://integrate.api.nvidia.com/v1/chat/completions", {
        method: "POST",
        headers: {
          "Authorization": "Bearer " + env.NVIDIA_API_KEY,
          "Content-Type": "application/json",
          "Accept": "text/event-stream"
        },
        body: JSON.stringify(payload)
      });
    } catch {
      return json({ error: "Could not connect to NVIDIA. Try again shortly." }, 502);
    }
    if (!upstream.ok) {
      const detail = (await upstream.text()).slice(0, 1200);
      return json({ error: "NVIDIA returned " + upstream.status + ": " + detail }, upstream.status);
    }
    return new Response(upstream.body, {
      status: 200,
      headers: {
        "content-type": "text/event-stream; charset=utf-8",
        "cache-control": "no-cache, no-transform",
        "x-accel-buffering": "no",
        "x-content-type-options": "nosniff"
      }
    });
  }
};
