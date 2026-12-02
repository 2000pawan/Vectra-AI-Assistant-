"use strict";

const EXAMPLES = [
  "My account got locked. How long until it unlocks by itself?",
  "What VPN server address should I use when working from home?",
  "What is the resolution target for a P2 ticket?",
  "How do I get a parking pass for the Gurugram office?",
];

const chat = document.getElementById("chat");
const form = document.getElementById("form");
const input = document.getElementById("input");
const send = document.getElementById("send");
const welcome = document.getElementById("welcome");
const examples = document.getElementById("examples");

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // never innerHTML: answers are untrusted text
  return node;
}

function scrollDown() {
  chat.scrollTop = chat.scrollHeight;
}

function addUser(text) {
  const msg = el("div", "msg user");
  msg.appendChild(el("div", "bubble", text));
  chat.appendChild(msg);
  scrollDown();
}

function addTyping() {
  const msg = el("div", "msg bot typing");
  const bubble = el("div", "bubble");
  for (let i = 0; i < 3; i++) bubble.appendChild(el("span", "dot"));
  msg.appendChild(bubble);
  chat.appendChild(msg);
  scrollDown();
  return msg;
}

function addBot(data) {
  const msg = el("div", "msg bot" + (data.abstained ? " abstained" : ""));
  msg.appendChild(el("div", "bubble", data.answer));

  const meta = el("div", "meta");
  if (data.citations && data.citations.length) {
    meta.appendChild(el("span", "label", "Source:"));
    data.citations.forEach((id) => meta.appendChild(el("span", "chip", id)));
  } else if (data.abstained) {
    meta.appendChild(el("span", "chip none", "Not covered by the knowledge base"));
  }
  if (meta.childNodes.length) msg.appendChild(meta);

  chat.appendChild(msg);
  scrollDown();
}

function addError(text) {
  const msg = el("div", "msg bot error");
  msg.appendChild(el("div", "bubble", text));
  chat.appendChild(msg);
  scrollDown();
}

async function ask(question) {
  if (welcome) welcome.remove();
  addUser(question);
  send.disabled = true;
  const typing = addTyping();
  try {
    const res = await fetch("/api/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    typing.remove();
    if (res.status === 429) {
      addError("You are sending messages too quickly. Please wait a minute and try again.");
    } else if (!res.ok) {
      addError("Something went wrong. Please try again, or raise a ticket with the IT service desk.");
    } else {
      addBot(await res.json());
    }
  } catch (err) {
    typing.remove();
    addError("Could not reach the server. Check your connection and try again.");
  } finally {
    send.disabled = false;
    input.focus();
  }
}

function autosize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 140) + "px";
}

function decodeEntities(s) {
  return s
    .replace(/&#(\d+);/g, (_, n) => String.fromCharCode(Number(n)))
    .replace(/&quot;/g, '"')
    .replace(/&apos;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&"); // keep this one last
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
   const question = decodeEntities(input.value.trim());
  if (!question || send.disabled) return;
  input.value = "";
  autosize();
  ask(question);
});

input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});
input.addEventListener("input", autosize);

EXAMPLES.forEach((q) => {
  const btn = el("button", "example", q);
  btn.type = "button";
  btn.addEventListener("click", () => ask(q));
  examples.appendChild(btn);
});

input.focus();
