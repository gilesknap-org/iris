// Installed in the pinned document alongside pageCommand. The observer supplies
// trusted activations from the local route scanner. Haiku can point out a next
// control but cannot activate it, supply recorded steps or authorize a save.
function teachingConversation(session, { live, scan, ask, render, close }) {
  const { scope, route } = session;
  const steps = [...(route.prefix || [])];
  const invitation =
    "I don’t know how to do that yet. Can you click the button you meant, or describe what you’re trying to do?";
  const turns = [{ iris: invitation }];
  const started = Date.now();
  let revision = 0, pending, reviewAt, stopped = false;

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

  function update() {
    reviewAt = undefined;
    clearTimeout(pending);
    const version = ++revision;
    // Let the click handler update the view before collecting visible controls.
    pending = setTimeout(() => respond(version), 0);
  }

  function next([kind, , label], trigger) {
    const last = steps.at(-1);
    if (steps.some(([previous]) => previous === kind)) return false;
    if (last && !["pane", "chooser"].includes(last[0])) return false;
    if (last?.[0] === "chooser")
      return kind === "menu" && trigger === last[2];
    return ["pane", "chooser", "tab", "group", "view"].includes(kind) && !!label;
  }

  function observe(item) {
    if (!active(revision)) return;
    if (reviewAt || !item || item.open || !next(item.step, item.trigger))
      return stop("Control or view did not match");
    steps.push(item.step);
    turns.push({ clicked: item.step.slice(0, 3) });
    update();
  }

  function answer(text, onset) {
    if (!active(revision) || !(onset >= started)) return;
    const word = text.trim().toLowerCase().replace(/[.!?]+$/, "");
    if (word === "cancel") return stop();
    if (reviewAt) {
      if (onset < reviewAt) return;
      if (word === "no") return stop("declined");
      if (word === "yes") return stop(undefined, steps);
    }
    if (!word) return;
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
      : "Remember “" + scope.command + "” on this site?";
    const summary = question + " · " + steps.map((step) => step[2]).join(" → ");
    turns.push({ iris: summary });
    render(summary, true);
    reviewAt = Date.now();
    return true;
  }

  async function respond(version) {
    // Allow one fresh snapshot or visual follow-up per turn. The worker owns
    // opt-in, visibility, capture and delivery. Images never enter this object.
    let requestVisual = false;
    try {
      for (let pass = 0; pass < 2 && active(version); pass++) {
        const items = scan();
        if (!items) return stop("View changed");
        const choices = items.filter(({ open, step, trigger }) =>
          !open && next(step, trigger),
        );
        const reply = await ask({
          goal: scope.command,
          turns: structuredClone(turns),
          steps: steps.map((step) => step.slice(0, 3)),
          controls: choices.map(({ step }) => step.slice(0, 3)),
          requestVisual,
          followUp: pass > 0,
        });
        if (!active(version)) return;
        if (!Array.isArray(reply)) break;
        const [verb, id, text] = reply;
        if (verb === "refresh" || verb === "visual") {
          requestVisual = verb === "visual";
          continue;
        }
        if (verb === "review" && review()) return;
        if (verb === "ask" && typeof text === "string" && text.trim()) {
          const question = text.trim().slice(0, 240);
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
  return { invitation, observe, answer, stop: (reason) => stop(reason) };
}
