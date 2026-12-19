"use strict";
const $ = id => document.getElementById(id);
const registering = location.pathname === "/register";
const mode = registering ? "register" : "login";
$("login-form").hidden = registering;
$("register-form").hidden = !registering;
$(registering ? "register-link" : "sign-in-link").setAttribute("aria-current", "page");
if (registering) {
  $("account-title").textContent = "Create your account";
  $("account-subtitle").textContent = "Register to book flights and manage your reservations.";
}
const form = $(mode + "-form");
const submit = $(mode + "-submit");
const error = $(mode + "-error");

async function request(path, body) {
  const response = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: body ? {"Content-Type": "application/json"} : {},
    body: body ? JSON.stringify(body) : undefined
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Unable to continue. Please try again.");
  return data;
}

function goHome(access) {
  const section = /^#(?:overview|Flight|Booking|Ticket|Payment|Airline|Airport|Aircraft|Passenger|Employee)$/.test(location.hash) ? location.hash : "";
  location.replace(section && access.operator ? "/dashboard" + section : "/" + access.account.role);
}

form.onsubmit = async event => {
  event.preventDefault();
  submit.disabled = true;
  error.hidden = true;
  try {
    await request("/api/auth/" + mode, Object.fromEntries(new FormData(form)));
    form.reset();
    goHome(await request("/api/access"));
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
  } finally {
    submit.disabled = false;
  }
};
request("/api/access").then(access => {
  if (access.account) goHome(access);
}).catch(() => {});
