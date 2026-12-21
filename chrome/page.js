// Chrome serializes this function into the focused document's isolated world.
// Keep DOM identities, destinations and the full validation record in that world.
function pageCommand(command, id, reply) {
  if (
    !document.hasFocus() ||
    document.hidden ||
    !/^https?:$/.test(location.protocol)
  )
    return;
  const state = (globalThis.irisPage ||= {});
  const all = (root, selector) => Array.from(root.querySelectorAll(selector));
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return (
      r.width &&
      r.height &&
      r.bottom > 0 &&
      r.right > 0 &&
      r.top < innerHeight &&
      r.left < innerWidth &&
      el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
      !el.closest("[inert],[hidden],[aria-hidden=true]")
    );
  };
  const hit = (el, r) =>
    el.contains(
      document.elementFromPoint(
        (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2,
        (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2,
      ),
    );
  const previous = state.notice;
  if (
    /^scroll (up|down)$/.test(command) &&
    previous?.isConnected &&
    previous.scrollHeight > previous.clientHeight
  ) {
    previous.scrollBy({
      top: previous.clientHeight * (command === "scroll down" ? 0.75 : -0.75),
      behavior: "smooth",
    });
    return { text: command, keepNotice: true };
  }
  previous?.remove();
  const overlays = all(
    document,
    "dialog[open],[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[aria-modal=true],:popover-open",
  ).filter(visible);
  const root =
    overlays.findLast((el) => el.contains(document.activeElement)) ||
    overlays.at(-1) ||
    document.body;
  const notice = (text, error = false) =>
    error ? { error: text } : { text, answer: true };
  if (/^scroll (up|down)$/.test(command)) {
    const panes = [root, ...all(root, "*")].filter(
      (el) =>
        el.scrollHeight > el.clientHeight &&
        el.clientHeight > 100 &&
        /auto|scroll/.test(getComputedStyle(el).overflowY) &&
        visible(el) &&
        hit(el, el.getBoundingClientRect()),
    );
    const area = (el) => el.clientWidth * el.clientHeight;
    const pane =
      panes.sort((a, b) => area(b) - area(a))[0] ||
      (root === document.body && document.scrollingElement);
    if (!pane) return { error: "No scrollable area" };
    pane.scrollBy({
      top: pane.clientHeight * (command === "scroll down" ? 0.75 : -0.75),
      behavior: "smooth",
    });
    return { text: command };
  }

  // Filter before clipping. Never inspect field values, code blocks or URLs for model context.
  const sensitive =
    /(password|passphrase|secret|credential|private[ _-]?key|api[ _-]?key|token\b|bearer\s|authorization|one.time.code|verification.code|recovery.code|seed phrase|cookie\s*[:=]|\bpin\b|\bsk[-_]|gh[pousr]_|github_pat_|AKIA|xox[baprs]-|https?:\/\/|[\w+/=-]{24,}|\d{6,}|(?:\d[ -]?){13,})/i;
  const excluded =
    "input,textarea,select,[contenteditable]:not([contenteditable=false]),[role=textbox],[role=searchbox],pre,code,kbd,samp,script,style,[autocomplete],form:has(input[type=password])";
  const clean = (s) => s?.replace(/\s+/g, " ").trim() || "";
  const norm = (s) => clean(s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " "));
  if (sensitive.test(command)) return { error: "Sensitive request withheld" };
  const controls =
    "a[href],button,summary,[role=link],[role=button],[role=tab],[role=treeitem],[role=menuitem],[role=option],[role=switch]";
  const groups =
    "article,li,tr,section,fieldset,[role=row],[role=listitem],[role=group],[role=article]";
  const landmarks =
    "nav,main,aside,header,footer,dialog,[role=navigation],[role=region],[role=dialog],[role=menu],[role=listbox],[role=tablist],[role=toolbar]";
  const headings = "h1,h2,h3,h4,h5,h6,[role=heading]";
  const text = new Map();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const tainted = new Set();
  for (let node; (node = walker.nextNode());) {
    const el = node.parentElement;
    if (!node.data.trim() || el.closest(excluded) || !visible(el)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const lines = [...range.getClientRects()];
    if (
      !lines.length ||
      !lines.every(
        (r) =>
          r.bottom > 0 &&
          r.top < innerHeight &&
          r.right > 0 &&
          r.left < innerWidth &&
          hit(el, r),
      )
    )
      continue;
    const owner =
      el.closest(controls + "," + headings + ",[role=status],p,dt,dd") || el;
    if (sensitive.test(node.data))
      tainted.add(el.closest("p,li,tr,dl,label,div,section") || owner);
    text.set(owner, clean((text.get(owner) || "") + " " + node.data));
  }
  const label = (el) =>
    clean(
      el?.getAttribute("aria-label") ||
        text.get(el) ||
        el?.getAttribute("title"),
    );
  const safe = (s, n = 120) => (sensitive.test(s) ? "" : s.slice(0, n));
  const danger =
    /\b(send|submit|approve|accept|authorize|confirm|delete|remove|discard|destroy|merge|pay|buy|order|purchase|checkout|publish|post|save|apply|upload|download|install|execute|run|close|archive|unsubscribe|sign ?out|log ?out|sign ?in|log ?in|reset|revoke|grant|share|deploy|cancel|reject|enable|disable|block|report|invite|create|new|edit|update|start|stop|commit|push|transfer|allow|deny|disconnect|uninstall|erase|clear|add|join|subscribe)\b/i;
  const privateNode = (el) => {
    for (let p = el; p; p = p.parentElement) if (tainted.has(p)) return true;
    return false;
  };
  const panelName = (value) =>
    norm(value)
      .replace(/^(?:toggle|show|open|hide|expand|collapse) (?:the )?/, "")
      .replace(/\bpane$/, "panel")
      .replace(/^(left|right) side panel$/, "$1 panel");
  const panel =
    /^(?:(?:left|right|side|details|main|navigation|information|tools) ){0,3}(?:panel|sidebar|drawer)$/;
  const theme = /^(?:dark|light) (?:mode|theme)$/;
  const target = command.replace(
    /^(?:open|show|switch(?: \w+)? to|go to|click|view|select|toggle|expand|turn on|turn off) (?:the )?/,
    "",
  );
  if (/^add /.test(command))
    return notice(
      "I can’t add controls. To navigate, say Iris open followed by a visible label.",
      true,
    );
  const items = [];
  const candidates = new Set([...all(root, controls), ...text.keys()]);
  for (const el of candidates) {
    if (el.closest(excluded) || privateNode(el) || !visible(el)) continue;
    const control = el.matches(controls);
    if (!control && el.closest(controls)) continue;
    const rect = el.getBoundingClientRect();
    if (control && !hit(el, rect)) continue;
    const title = control ? label(el) : text.get(el);
    if (!title || sensitive.test(title) || sensitive.test(text.get(el) || ""))
      continue;
    const region = el.closest(landmarks);
    const group = el.closest(groups);
    const role = el.matches(headings)
      ? "heading"
      : el.matches("a")
        ? "link"
        : el.getAttribute("role") || el.localName;
    if (!/^[a-z]{1,20}$/.test(role) || sensitive.test(role)) continue;
    const row = { role, label: title.slice(0, 150) };
    if (region)
      row.region = clean(
        safe(region.getAttribute("role") || region.localName, 20) +
          " " +
          safe(label(region), 60),
      );
    if (group) {
      const heading = group.querySelector(headings);
      row.group = safe(
        label(group) || (!privateNode(heading) && text.get(heading)) || "",
        80,
      );
    }
    if (control) {
      const current = el.getAttribute("aria-current");
      if (current && current !== "false") row.current = true;
      if (el.matches("[aria-selected=true]")) row.selected = true;
      if (el.matches(":focus")) row.focused = true;
      if (el.hasAttribute("aria-expanded"))
        row.expanded = el.getAttribute("aria-expanded") === "true";
      const toggle = el.matches("[aria-pressed],[role=switch],[aria-checked]");
      const state =
        el.getAttribute("aria-expanded") ??
        el.getAttribute("aria-checked") ??
        el.getAttribute("aria-pressed");
      if (state === "true" || state === "false") row.on = state === "true";
      const effect = panelName(title);
      const visibility = panel.test(effect);
      const preference =
        toggle &&
        theme.test(effect) &&
        effect === target &&
        /^(turn on|turn off|toggle|switch to) /.test(command);
      const link = el.closest("a");
      const allowed = link
        ? /^https?:$/.test(link.protocol) &&
          !link.hasAttribute("download") &&
          !link.username &&
          !link.password &&
          !danger.test(norm(link.href)) &&
          !sensitive.test(link.search)
        : visibility ||
          preference ||
          el.matches(
            "summary,[role=tab],[role=treeitem],[aria-expanded],[aria-controls],[aria-current]",
          ) ||
          !!el.closest("nav,[role=navigation],[role=tablist]") ||
          /^(open|view|show|go to|toggle|details|more info)\b/i.test(title);
      row.navigable =
        !!allowed &&
        (!toggle || visibility || preference) &&
        (!toggle ||
          !/\b(permission|access|security|privacy|admin|camera|microphone|location)\b/i.test(
            [title, text.get(el), el.title, row.group, row.region].join(" "),
          )) &&
        !el.closest("[aria-disabled=true],:disabled,form") &&
        !danger.test(
          norm(title + " " + (text.get(el) || "") + " " + el.title),
        ) &&
        !el.matches("button[type=submit]") &&
        !el.form;
    }
    const identity = JSON.stringify([row, title, el.closest("a")?.href]);
    items.push({ el, row, rect, group, region, identity });
  }
  items.sort((a, b) => a.rect.top - b.rect.top || a.rect.left - b.rect.left);
  const chosen = items
    .filter((x) => x.row.navigable !== undefined)
    .slice(0, 80);
  for (const item of items)
    if (chosen.length < 100 && item.row.navigable === undefined)
      chosen.push(item);
  const entries = items.filter((x) => chosen.includes(x));
  const rows = {};
  const groupsSeen = new Map();
  for (const [i, { row, group, rect }] of entries.entries()) {
    if (group) {
      if (!groupsSeen.has(group)) groupsSeen.set(group, groupsSeen.size + 1);
      row.group = clean(groupsSeen.get(group) + " " + row.group);
    }
    row.xy = [Math.round(rect.left), Math.round(rect.top)];
    rows[i + 1] = row;
  }
  const signature = JSON.stringify([
    location.href,
    rows,
    entries.map(({ el }) => [el.closest("a")?.href, label(el)]),
  ]);
  const snapshot = {
    id,
    signature,
    root,
    url: location.href,
    entries,
    nodes: entries.map((e) => e.el),
    focus: document.activeElement,
  };
  const same = (old) =>
    old &&
    old.signature === signature &&
    old.root === root &&
    old.focus === snapshot.focus &&
    snapshot.nodes.every((el, i) => old.nodes[i] === el);
  const keys = Object.keys(rows).filter((k) => rows[k].navigable);
  const navigate =
    /^(open|show|switch(?: \w+)? to|turn on|turn off|go to|take me to|jump to|view|click|select|expand|toggle|next|previous)\b/.test(
      command,
    );
  const ordinal = command.match(
    /^(?:the )?(first|second|third|fourth|fifth)(?: one)?$/,
  );
  const position = (word) =>
    ["first", "second", "third", "fourth", "fifth"].indexOf(word);
  function activate(key) {
    if (!keys.includes(key) || (!navigate && !ordinal) || danger.test(command))
      return notice(
        "I can’t verify safe navigation. Review and confirm the action manually on the page.",
        true,
      );
    const el = entries[Number(key) - 1].el;
    if (!el.isConnected || !hit(el, el.getBoundingClientRect())) return;
    const link = el.closest("a");
    if (
      link &&
      new URL(link.href).origin !== location.origin &&
      norm(command.replace(/^(open|click|go to|view) /, "")) !==
        norm(rows[key].label)
    )
      return notice(
        "For an external link, say “open” followed by its exact label.",
        true,
      );
    const row = rows[key];
    if (
      el.matches("[aria-pressed],[role=switch],[aria-checked]") ||
      (panel.test(panelName(row.label)) && row.on !== undefined)
    ) {
      const name = panelName(row.label);
      if (
        !navigate ||
        panelName(target) !== name ||
        !/^(toggle|open|show|expand|turn on|turn off|switch to|click) /.test(
          command,
        )
      )
        return notice("Name the exact panel or preference to toggle.", true);
      if (!/^(toggle|click) /.test(command)) {
        if (row.on === undefined)
          return notice(
            "Current state unknown. Check the control first.",
            true,
          );
        if (row.on === !command.startsWith("turn off "))
          return { text: row.label + " is already " + (row.on ? "on" : "off") };
      }
    }
    el.click();
    return {
      text: (row.on === undefined ? "Opened " : "Toggled ") + row.label,
    };
  }
  if (!reply) {
    const pending = state.choice;
    delete state.choice;
    if (ordinal) {
      if (!same(pending) || Date.now() > pending.expires)
        return notice("Please name the control again.", true);
      return activate(pending.keys[position(ordinal[1])]);
    }
    if (!entries.length)
      return notice("No visible controls or readable text.", true);
    if (navigate) {
      const exact = Object.keys(rows).filter(
        (k) =>
          rows[k].navigable !== undefined &&
          (norm(rows[k].label) === target ||
            (panel.test(panelName(target)) &&
              panelName(rows[k].label) === panelName(target)) ||
            (/^switch /.test(command) &&
              norm(rows[k].label.split(",")[0]) === target)),
      );
      if (exact.length === 1) return activate(exact[0]);
      if (exact.length > 1) {
        state.choice = {
          ...snapshot,
          keys: exact,
          expires: Date.now() + 12000,
        };
        return notice(
          "Which one? Say “the first one” or “the second one” in screen order.",
          true,
        );
      }
      const numbered = target.match(
        /^(first|second|third|fourth|fifth) (\w+)$/,
      );
      if (numbered) {
        const group = keys.filter((k) =>
          norm(rows[k].region || "").endsWith(" " + numbered[2] + "s"),
        );
        const region = entries[Number(group[0]) - 1]?.el.closest(landmarks);
        if (
          region &&
          region.querySelectorAll(controls).length === group.length &&
          group.every(
            (k) =>
              entries[Number(k) - 1].el.closest(landmarks) === region &&
              rows[k].role === rows[group[0]].role,
          )
        )
          return activate(group[position(numbered[1])]);
      }
    }
    state.snapshot = snapshot;
    setTimeout(() => {
      if (state.snapshot === snapshot) delete state.snapshot;
    }, 20000);
    if (new TextEncoder().encode(JSON.stringify(rows)).length > 63000)
      return notice("Too many controls. Narrow the view and try again.", true);
    const app = document
      .querySelector('meta[name="application-name"]')
      ?.content.trim();
    const application =
      app && /^[a-z][a-z -]{0,30}$/i.test(app) && !sensitive.test(app)
        ? app
        : undefined;
    return { rows, application };
  }
  const prior = state.snapshot;
  if (prior?.id !== id) return;
  delete state.snapshot;
  const [verb, originalKey, note] = reply;
  let key = originalKey;
  if (!same(prior)) {
    // A live feed can change IDs and positions while a navigation region
    // stays intact. Validate that region and remap by the original DOM node.
    if (
      verb !== "open" ||
      prior.url !== location.href ||
      prior.root !== root ||
      prior.focus !== snapshot.focus
    )
      return;
    const target = prior.entries[Number(key) - 1];
    if (!target?.row.navigable) return;
    const region = target.region;
    if (!region || !region.isConnected) return;
    const name = norm(target.row.label.split(",")[0]);
    const named =
      name.length >= 4 &&
      (" " + norm(command) + " ").includes(" " + name + " ") &&
      [prior.entries, entries].every(
        (list) =>
          list.filter(
            (item) =>
              item.row.navigable && norm(item.row.label.split(",")[0]) === name,
          ).length === 1,
      );
    const siblings = (list) =>
      list.filter(
        (item) => item.region === region && (!named || item.el === target.el),
      );
    const before = siblings(prior.entries);
    const after = siblings(entries);
    if (
      before.length !== after.length ||
      before.some(
        (item, i) =>
          item.el !== after[i].el || item.identity !== after[i].identity,
      )
    )
      return;
    const index = entries.findIndex((item) => item.el === target.el);
    if (index < 0) return;
    key = String(index + 1);
  }
  if (verb === "open") {
    if (!keys.includes(key))
      return notice(
        "That target isn't an enabled navigation control. Check its label or confirm the action manually.",
        true,
      );
    const duplicates = keys.filter(
      (k) =>
        rows[k].label === rows[key].label &&
        rows[k].group === rows[key].group &&
        rows[k].region === rows[key].region,
    );
    if (duplicates.length === 1) {
      if (
        panel.test(panelName(rows[key].label)) &&
        panelName(rows[key].label) !== panelName(target)
      )
        return notice(
          "I can’t verify that destination. To look there, name the visible control: " +
            rows[key].label,
          true,
        );
      return activate(key);
    }
    if (navigate)
      state.choice = {
        ...snapshot,
        keys: duplicates,
        expires: Date.now() + 12000,
      };
    return notice(
      "Multiple controls match. Please specify their position.",
      true,
    );
  }
  if (verb === "clarify") {
    const options = keys.filter((k) =>
      key
        .split(",")
        .map((s) => s.trim())
        .includes(k),
    );
    if (
      navigate &&
      options.length < 2 &&
      !note.startsWith("Haiku unavailable")
    ) {
      const panels = keys.filter(
        (k) =>
          panel.test(panelName(rows[k].label)) &&
          panelName(rows[k].label) !== panelName(target) &&
          rows[k].on !== true,
      );
      const step = panels.length === 1 ? panels[0] : undefined;
      return notice(
        step
          ? "I can’t see that destination. Say “open " +
              panelName(rows[step].label) +
              "” to look there, then name a visible control."
          : "I can’t see a unique destination. Name a visible control or reveal more of the page.",
        true,
      );
    }
    if (navigate && options.length > 1)
      state.choice = {
        ...snapshot,
        keys: options,
        expires: Date.now() + 12000,
      };
  }
  return notice(
    (!sensitive.test(note) && note) || "Please repeat the request.",
    verb !== "answer",
  );
}

// Inject separately so browser and microphone feedback needs no page scan.
function showNotice(text, brief) {
  if (document.hidden || !document.hasFocus() || !document.body) return false;
  const state = (globalThis.irisPage ||= {});
  state.notice?.remove();
  const box = document.createElement("div");
  box.popover = "manual";
  box.setAttribute("role", "status");
  box.style.cssText = `all:initial;display:block;position:fixed;inset:16px 0 auto;
      margin:0 auto;box-sizing:border-box;width:min(38rem,calc(100vw - 32px));
      max-height:min(70dvh,calc(100dvh - 32px));overflow:auto;overscroll-behavior:contain;
      padding:16px 20px;border-radius:12px;background:#241d40;color:white;
      font:16px/1.5 system-ui;box-shadow:0 4px 24px #0004;white-space:pre-wrap;
      overflow-wrap:anywhere;pointer-events:auto;user-select:text;color-scheme:dark`;
  const close = document.createElement("button");
  close.type = "button";
  close.setAttribute("aria-label", "Dismiss Iris response");
  close.textContent = "×";
  close.style.cssText =
    "all:unset;float:right;position:sticky;top:0;padding:0 6px;margin-left:10px;background:#241d40;color:white;cursor:pointer;font:22px/1 system-ui";
  close.onclick = () => box.remove();
  box.append(close, "Iris · " + text);
  document.body.append(box);
  box.showPopover();
  state.notice = box;
  const timeout = brief
    ? 3000
    : Math.max(12000, text.split(/\s+/).length * 400);
  let timer;
  const resume = () => {
    clearTimeout(timer);
    timer = setTimeout(() => box.remove(), timeout);
  };
  box.onpointerenter = () => clearTimeout(timer);
  box.onpointerleave = resume;
  resume();
  return true;
}
