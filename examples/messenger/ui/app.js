// Messenger's page: its channels and the group's agents beside, a conversation, and what you write -- read from its own
// program every second (/api/state), sent to it (/api/send). A direct conversation's key is "dm:<the agent's channel>".
const $ = (id) => document.getElementById(id);
let current = new URLSearchParams(location.hash.slice(1)).get("c") || "general";
let last = 0; // the latest message shown of `current`
let state = { channels: [], agents: [], lighthouse: {} };
let prev = null; // the last message drawn: a run of one author's messages drawn as one

const isDM = (c) => c.startsWith("dm:");
const agentOf = (c) => state.agents.find((a) => "dm:" + a.channel === c);
const statusOf = (a) => {
  const s = a && a.status;
  const kind = Array.isArray(s) ? String(s[0] || "") : String(s || "");
  const words = Array.isArray(s) ? String(s[1] || "") : "";
  return { busy: /run|work|busy|think|tool/i.test(kind), kind, words };
};
const hhmm = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

function open(c) {
  if (c === current) return;
  current = c;
  last = 0;
  prev = null;
  $("messages").replaceChildren();
  history.replaceState(null, "", "#c=" + encodeURIComponent(c));
  draw();
  poll();
  $("text").focus();
}

function row(label, on, onclick, lead, what) {
  const li = document.createElement("li");
  li.className = "row" + (on ? " on" : "");
  li.append(lead);
  const l = document.createElement("span");
  l.className = "label";
  l.textContent = label;
  li.append(l);
  if (what) {
    const w = document.createElement("span");
    w.className = "what";
    w.textContent = what;
    li.append(w);
  }
  li.onclick = onclick;
  return li;
}

function draw() {
  const g = state.lighthouse || {};
  const st = $("lighthouse");
  st.className = "status " + (g.connected ? "on" : "off");
  st.textContent = g.connected ? "Connected to Lighthouse" : g.available === false ? "On its own (no Lighthouse)" : "Lighthouse not running";
  $("group").textContent = g.connected && g.group ? "· " + g.group : "";

  $("channels").replaceChildren(
    ...state.channels.map((c) => {
      const hash = document.createElement("span");
      hash.className = "hash";
      hash.textContent = "#";
      return row(c.name, current === c.name, () => open(c.name), hash);
    }),
  );
  $("agents").replaceChildren(
    ...state.agents.map((a) => {
      const s = statusOf(a);
      const dot = document.createElement("span");
      dot.className = "dot " + (a.gone ? "" : s.busy ? "busy" : "idle");
      const what = a.gone ? "not in the group" : s.busy ? "working" : "";
      return row(a.name, current === "dm:" + a.channel, () => open("dm:" + a.channel), dot, what);
    }),
  );
  $("agents-none").textContent = g.connected
    ? state.agents.some((a) => !a.gone) ? "" : "No agents in this group yet."
    : "Agents appear once Lighthouse is running.";

  const a = agentOf(current);
  if (isDM(current)) {
    $("name").textContent = a ? a.name : "an agent";
    const here = a && !a.gone;
    $("sub").textContent = here ? "direct messages · an agent in Lighthouse" : "not in the group now: it won't get new messages";
    $("text").placeholder = here ? `Message ${a.name}` : "This agent isn't in the group now";
  } else {
    $("name").textContent = "#" + current;
    $("sub").textContent = state.agents.some((a) => !a.gone) ? "write @name to ask an agent here" : "";
    $("text").placeholder = `Message #${current}`;
  }
  let typing = $("typing");
  if (!typing) {
    typing = document.createElement("div");
    typing.id = "typing";
    typing.className = "typing";
    $("log").append(typing);
  }
  typing.textContent = isDM(current) && a && statusOf(a).busy ? `${a.name} is working…` : "";
  $("empty").hidden = $("messages").children.length > 0;
  $("empty").textContent = isDM(current) ? "No messages yet. Say hello." : "No messages in this channel yet.";
}

function text(t) {
  // its text, an agent's @name marked -- as text nodes, never HTML
  const span = document.createElement("div");
  span.className = "text";
  const names = state.agents.map((a) => a.name).sort((x, y) => y.length - x.length);
  let rest = t;
  while (rest) {
    let at = -1, hit = "";
    for (const n of names) {
      const i = rest.toLowerCase().indexOf("@" + n.toLowerCase());
      if (i >= 0 && (at < 0 || i < at)) (at = i), (hit = rest.slice(i, i + n.length + 1));
    }
    if (at < 0) {
      span.append(rest);
      break;
    }
    span.append(rest.slice(0, at));
    const m = document.createElement("span");
    m.className = "mention";
    m.textContent = hit;
    span.append(m);
    rest = rest.slice(at + hit.length);
  }
  return span;
}

function add(m) {
  const li = document.createElement("li");
  const cont = prev && prev.author === m.author && prev.kind === m.kind && m.at - prev.at < 300;
  li.className = `msg ${m.kind}${cont ? " cont" : ""}`;
  li.dataset.id = m.id;
  if (m.agent) li.dataset.agent = m.agent;
  const av = document.createElement("div");
  av.className = "avatar";
  av.textContent = (m.author || "?").trim().charAt(0).toUpperCase();
  const body = document.createElement("div");
  body.className = "body";
  const who = document.createElement("div");
  who.className = "who";
  const b = document.createElement("b");
  b.textContent = m.author;
  who.append(b);
  if (m.kind === "agent") {
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = "agent";
    who.append(tag);
  }
  const time = document.createElement("time");
  time.textContent = hhmm(m.at);
  who.append(time);
  body.append(who, text(m.text));
  if (m.note) {
    const n = document.createElement("div");
    n.className = "note" + (/^not sent/.test(m.note) ? " warn" : "");
    n.textContent = m.note;
    body.append(n);
  }
  li.append(av, body);
  $("messages").append(li);
  prev = m;
}

async function poll() {
  const asked = current;
  try {
    const r = await fetch(`/api/state?channel=${encodeURIComponent(asked)}&after=${last}`);
    const got = await r.json();
    if (asked !== current) return; // (another conversation opened meanwhile)
    state = got;
    const log = $("log");
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    for (const m of got.messages) if (m.id > last) add(m), (last = m.id);
    for (const a of got.agents) // (an agent named since its messages were drawn: its name now)
      for (const b of document.querySelectorAll(`.msg.agent[data-agent="${CSS.escape(a.channel)}"] .who b`))
        if (b.textContent !== a.name && !a.gone) b.textContent = a.name;
    draw();
    if (atEnd || got.messages.length) log.scrollTop = log.scrollHeight;
  } catch {
    $("lighthouse").textContent = "Messenger isn't running";
    $("lighthouse").className = "status off";
  }
}

$("composer").onsubmit = async (e) => {
  e.preventDefault();
  const t = $("text").value.trim();
  if (!t) return;
  $("send").disabled = true;
  try {
    const r = await fetch("/api/send", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel: current, text: t }),
    });
    const got = await r.json();
    if (got.error) $("sub").textContent = got.error;
    else $("text").value = "";
  } finally {
    $("send").disabled = false;
    $("text").style.height = "";
    poll();
  }
};
$("text").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $("composer").requestSubmit();
  }
};
$("text").oninput = () => {
  const t = $("text");
  t.style.height = "";
  t.style.height = Math.min(t.scrollHeight, 180) + "px";
};
$("new-channel").onclick = () => {
  $("channel-form").hidden = false;
  $("channel-name").focus();
};
$("channel-form").onsubmit = async (e) => {
  e.preventDefault();
  const name = $("channel-name").value;
  const r = await fetch("/api/channels", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  const got = await r.json();
  $("channel-form").hidden = true;
  $("channel-name").value = "";
  if (got.error) $("sub").textContent = got.error;
  else open(got.name);
};
$("channel-name").onkeydown = (e) => e.key === "Escape" && ($("channel-form").hidden = true);

draw();
poll();
setInterval(poll, 1000);
