// Installed in the pinned document alongside pageCommand. The observer supplies
// trusted activations from the local route scanner. Haiku can point out a next
// control but cannot activate it, supply recorded steps or authorize a save.
function teachingConversation(session, { live, scan, ask, render, close, waiting, awaitingConsent }) {
  const { scope, route } = session;
  const steps = [...(route.prefix || [])];
  const invitation = route.explanation
    ? route.explanation + " Can you click the button you meant, or describe what you wanted?"
    : "I don’t know how to do that yet. Can you click the button you meant, or describe what you’re trying to do?";
  const turns = (route.turns || []).flatMap(({ question, answer }) => [
    { iris: question }, { user: answer },
  ]);
  turns.push({ iris: invitation });
  const started = Date.now();
  let revision = 0, pending, interrupted = false, reviewAt, stopped = false;

  function stop(reason, save) {
    if (stopped) return;
    stopped = true;
    clearTimeout(pending);
    close(save ? { save, intent: save.at(-1)[2] } : reason ? { reason } : {});
  }

  function active(version) {
    if (stopped || version !== revision) return false;
    if (live()) return true;
    stop("Teaching session expired");
    return false;
  }

  let interruptedConsent = false, lastTab, chooser;

  function interrupt(received = false) {
    if (reviewAt || !active(revision)) return;
    interruptedConsent = !received && !!awaitingConsent?.();
    interrupted = !received && pending !== undefined;
    clearTimeout(pending);
    revision++;
    waiting?.(received);
  }

  function update(delay = 0, skipVisual = false) {
    reviewAt = undefined;
    interrupt(true);
    if (stopped) return;
    const version = revision;
    pending = setTimeout(async () => {
      await respond(version, skipVisual);
      if (version === revision) pending = undefined;
    }, delay);
  }

  function next([kind, , label], trigger) {
    const last = steps.at(-1);
    if (steps.some(([previous]) => previous === kind)) return false;
    if (last && !["pane", "chooser"].includes(last[0])) return false;
    if (last?.[0] === "chooser")
      return kind === "menu" && trigger === last[2];
    return ["pane", "chooser", "tab", "group", "view"].includes(kind) && !!label;
  }

  // Some choosers set aria-controls only after opening. Bind the live
  // menu when visible and verify it again before accepting its item.
  function sameMenu(item) {
    if (!chooser || item.triggerElement !== chooser.el) return false;
    chooser.controls ??= item.menuId;
    return item.menuId === chooser.controls;
  }

  function observe(item) {
    if (!active(revision)) return;
    if (reviewAt || !item) return stop("Control or view did not match");
    // Reconsider an inferred opener when the user changes destinations.
    // Never drop a pane that the user explicitly demonstrated.
    if (item.restoring && (!steps.length || (steps.length === 1 && steps[0] === route.opener))) {
      steps.length = 0;
      return update(200);
    }
    if (item.open) return stop("Control or view did not match");
    if (item.step[0] === "menu" && !sameMenu(item))
      return stop("Control or view did not match");
    // A click on the consent panel may have dismissed the page menu.
    // Reopening its verified trigger restores the same step, never a second one.
    const last = steps.at(-1);
    if (last?.[0] === "chooser" && chooser && item.el === chooser.el &&
        (!item.el.hasAttribute("aria-controls") ||
          chooser.controls === item.el.getAttribute("aria-controls")) &&
        last.slice(0, 3).every((value, i) => value === item.step[i]))
      return update(200);
    // Only substitute an alternative in the same live tab list. Retain both
    // clicks in the conversation, but never replay the rejected selection.
    const list = lastTab?.closest('[role="tablist"]');
    if (list && item.step[0] === "tab" && steps.at(-1)?.[0] === "tab" &&
        lastTab !== item.el && list === item.el.closest('[role="tablist"]'))
      steps.pop();
    if (steps.length === 1 && steps[0] === route.opener) steps.pop();
    if (!steps.length && item.opener) steps.push(item.opener);
    if (!next(item.step, item.trigger))
      return stop("Control or view did not match");
    lastTab = item.step[0] === "tab" ? item.el : undefined;
    if (item.step[0] === "chooser")
      chooser = { el: item.el, controls: item.el.getAttribute("aria-controls") };
    steps.push(item.step);
    turns.push({ clicked: item.step.slice(0, 3) });
    // Let the newly opened view mount. Another click supersedes this wait.
    update(200);
  }

  function answer(text, onset) {
    if (!active(revision) || !(onset >= started)) return;
    const word = text.trim().toLowerCase().replace(/[.!?]+$/, "");
    if (word === "cancel") return stop();
    if (reviewAt && onset < reviewAt) return;
    if (reviewAt && word === "no") return stop("declined");
    // Speech onset invalidates the prompt and its in-flight request. Resume
    // the text-only follow-up without asking again or forwarding a refusal.
    if (word === "no" && (interruptedConsent || awaitingConsent?.()))
      return update(0, true);
    if (reviewAt && word === "yes") return stop(undefined, steps);
    if (!word) {
      // Retry only a superseded request. Never repeat an activation, reuse
      // screenshot consent or add a filler to the model conversation.
      if (interrupted) update();
      return;
    }
    turns.push({ user: text.trim() });
    update();
  }

  function review() {
    const intent = steps.at(-1)?.[2];
    if (!/^(pane )?(chooser menu|tab|view|group)$/.test(
      steps.map(([kind]) => kind).join(" "),
    )) return false;
    const replacing = session.correction !== undefined;
    const question = replacing
      ? "Replace “" + scope.command + "” on this site with “open " + intent + "”?"
      : "Remember “" + scope.command + "”" +
        (route.intent === intent ? "" : " as “open " + intent + "”") + " on this site?";
    const summary = question + " · " + steps.map((step) => step[2]).join(" → ");
    turns.push({ iris: summary });
    render(summary, true);
    reviewAt = Date.now();
    return true;
  }

  async function respond(version, skipVisual) {
    // Allow one fresh snapshot or visual follow-up per turn. The worker owns
    // opt-in, visibility, capture and delivery. Images never enter this object.
    let requestVisual = false;
    try {
      for (let pass = skipVisual ? 1 : 0; pass < 2 && active(version); pass++) {
        if (pass) {
          await new Promise((resolve) => setTimeout(resolve, 200));
          if (!active(version)) return;
        }
        const items = scan();
        if (!items) return stop("View changed");
        if (steps.at(-1)?.[0] === "chooser" &&
            items.some(item => item.step[0] === "menu" && !sameMenu(item)))
          return stop("Control or view did not match");
        const choices = items.filter(({ open, step, trigger }) =>
          !open && next(step, trigger),
        );
        const reply = await ask({
          goal: scope.command,
          turns: structuredClone(turns),
          steps: steps.map((step) => step.slice(0, 3)),
          controls: choices.map(({ step }) => step.slice(0, 3)),
          requestVisual, skipVisual,
          followUp: pass > 0,
        }, () => active(version));
        if (!active(version)) return;
        if (!Array.isArray(reply)) break;
        const [verb, id, text] = reply;
        if (verb === "refresh" || verb === "visual") {
          requestVisual = verb === "visual";
          continue;
        }
        if (verb === "review" && review()) return;
        if ((verb === "ask" || verb === "revise") && typeof text === "string" && text.trim()) {
          // Asking about the preview leaves the demonstration intact. Revision
          // can drop a rejected destination, never add or activate a step.
          if (verb === "revise" && steps.length) {
            const rejected = steps.pop();
            if (rejected[0] === "menu" && !items.some(item => item.trigger === steps.at(-1)[2]))
              steps.pop();
          }
          const question = text.trim();
          turns.push({ iris: question });
          return render(question, false);
        }
        if (verb === "suggest" && typeof id === "string" && /^\d+$/.test(id)) {
          const choice = choices[Number(id)];
          const current = scan();
          if (!current) return stop("View changed");
          if (!choice || !current.some(({ el, step, open }) =>
            !open && el === choice.el && JSON.stringify(step) === JSON.stringify(choice.step),
          )) continue;
          const question = "Can you click “" + choice.step[2] + "”?";
          turns.push({ iris: question });
          return render(question, false);
        }
        break;
      }
    } catch {
      // Keep the same observations so retry never requires another activation.
    }
    if (active(version))
      render("Haiku couldn’t help just now. Say Retry or Cancel.", false);
  }

  render(invitation, false);
  return { invitation, observe, answer, interrupt, stop: (reason) => stop(reason) };
}

// The navigation observer attaches to signal, ignores host, and calls
// interrupt at the start of a trusted press or speech before its result arrives.
function teachingPanel(session, { live, scan, ask, close }) {
  const lifetime = new AbortController();
  const { signal } = lifetime;
  const host = document.createElement("div");
  host.popover = "manual";
  host.setAttribute("role", "region");
  host.setAttribute("aria-label", "Teach Iris");
  host.style.cssText = `all:initial;display:flex;flex-direction:column;position:fixed;inset:12px 12px auto auto;
    margin:0 auto;box-sizing:border-box;width:min(480px,calc(100vw - 24px));
    max-height:calc(100dvh - 24px);overflow:hidden;padding:12px 16px;
    border-radius:12px;background:#241d40;color:white;font:16px/1.5 system-ui;
    box-shadow:0 4px 24px #0004;overflow-wrap:anywhere;color-scheme:dark`;
  const shadow = host.attachShadow({ mode: "closed" });
  const body = document.createElement("div");
  body.setAttribute("role", "status");
  body.setAttribute("aria-atomic", "true");
  body.style.cssText = "overflow:auto;overscroll-behavior:contain";
  const heading = document.createElement("div");
  heading.style.cssText = "color:#ffcf70;font-weight:700";
  const actions = document.createElement("div");
  actions.style.cssText = "display:flex;flex:none;justify-content:end;gap:8px;margin-top:8px";
  const footer = document.createElement("div");
  footer.style.cssText = "flex:none;margin-top:24px;border-top:1px solid #aaa1c9;padding-top:8px;font-weight:700";
  shadow.append(body, actions, footer);
  document.body.append(host);
  host.showPopover();

  let timer, deadline, consent, reviewing = false;
  const visible = () => !signal.aborted && live() && Date.now() < deadline &&
    host.matches(":popover-open") &&
    host.checkVisibility({ opacityProperty: true, visibilityProperty: true });

  function button(label, action) {
    const element = document.createElement("button");
    element.type = "button";
    element.textContent = label;
    element.style.cssText = "font:inherit;padding:4px 12px;cursor:pointer";
    element.onclick = (event) => {
      event.stopPropagation();
      if (event.isTrusted && visible() && actions.contains(element)) action();
    };
    actions.append(element);
  }

  // Keep the top edge clear over route controls. If both sides are busy
  // (or the viewport is narrow), move below the controls instead.
  function position() {
    if (signal.aborted || reviewing) return;
    host.style.pointerEvents = "none";
    const controls = scan() || [];
    host.style.pointerEvents = "auto";
    const top = controls.map(({ el }) => el.getBoundingClientRect())
      .filter((rect) => rect.top < host.offsetHeight + 12);
    const width = host.offsetWidth + 12;
    host.style.inset = top.every((rect) => rect.right < innerWidth - width)
      ? "12px 12px auto auto"
      : top.every((rect) => rect.left > width)
        ? "12px auto auto 12px"
        : "auto 12px 12px auto";
  }

  function renew(duration) {
    clearTimeout(timer);
    deadline = Date.now() + duration;
    timer = setTimeout(() => chat.stop("Teaching timed out"), duration);
  }

  function render(message, review = false, title = "Waiting for your reply") {
    consent?.(false);
    reviewing = review;
    renew(review ? 12000 : 30000);
    if (review) host.style.inset = "12px 12px auto auto";
    else requestAnimationFrame(position);
    heading.textContent = review ? "Confirm" : title;
    body.replaceChildren(heading, message);
    body.scrollTop = 0;
    actions.replaceChildren();
    if (review) {
      button("Yes", () => chat.answer("yes", Date.now()));
      button("No", () => chat.answer("no", Date.now()));
    } else button("Cancel", () => chat.stop());
    footer.textContent = (review
      ? "Listening · Say Yes or No within 12 seconds."
      : "Listening and watching for clicks.") + " Say Cancel to stop.";
  }

  function waiting(received = true) {
    if (!received && !consent && heading.textContent !== "Capturing screenshot") return renew(30000);
    render("You can keep talking or clicking.", false, "Listening");
  }

  // The worker checks mode and Chrome permission independently. These callbacks
  // belong to one request only and cannot be reused by a later turn.
  async function request(data, current) {
    let finished = false, prompted = false, approved = false, capturing = false;
    const active = () => !finished && current();
    try {
      return await ask(data, {
        active,
        approve() {
          if (!active() || !data.requestVisual || prompted || capturing) return false;
          prompted = true;
          render("Share one fresh screenshot of this visible tab with Anthropic? Everything visible may be shared.", false, "Confirm screenshot");
          return new Promise((resolve) => {
            consent = (approved) => {
              consent = undefined;
              resolve(approved);
            };
            const choose = (answer) => {
              approved = answer;
              consent(approved);
              waiting();
            };
            button("Skip", () => choose(false));
            button("Share once", () => choose(true));
          });
        },
        async capturing() {
          if (!active() || (prompted && !approved) || capturing) return false;
          capturing = true;
          render("Sharing a visible tab screenshot with Anthropic.", false, "Capturing screenshot");
          // Give the indicator a paint before allowing capture.
          await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          return active();
        },
      });
    } finally {
      finished = true;
      if (current() && (consent || capturing)) waiting();
    }
  }

  const chat = teachingConversation(session, {
    live: visible, scan, ask: request, render, waiting, awaitingConsent: () => !!consent,
    close(result) {
      clearTimeout(timer);
      lifetime.abort();
      consent?.(false);
      host.remove();
      close(result);
    },
  });
  for (const event of ["pagehide", "visibilitychange", "blur", "popstate", "hashchange"])
    window.addEventListener(event, () => chat.stop("Page left"), { signal });
  host.addEventListener("toggle", () => {
    if (!host.matches(":popover-open")) chat.stop("Panel closed");
  }, { signal });
  window.addEventListener("keydown", (event) => {
    if (!event.isTrusted) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopImmediatePropagation();
      chat.stop();
    } else if (consent && event.key === "Tab" && event.target !== host) {
      event.preventDefault();
      event.stopImmediatePropagation();
      actions.children[1].focus();
    } else if (reviewing && event.key === "Tab") {
      event.preventDefault();
      event.stopImmediatePropagation();
      const [yes, no] = actions.children;
      const focused = shadow.activeElement;
      (focused ? (focused === yes ? no : yes) : event.shiftKey ? no : yes).focus();
    } else if (event.target === host) {
      event.stopImmediatePropagation();
    } else if (reviewing && ["Enter", " "].includes(event.key)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, { capture: true, signal });
  return { ...chat, host, signal, get reviewing() { return reviewing; } };
}
