// Chrome serializes this function into the focused document's isolated world.
// Keep DOM identities, destinations and the full validation record in that world.
function pageCommand(command, id, reply, dialogue, revealed) {
  if (
    !document.hasFocus() ||
    document.hidden ||
    !/^https?:$/.test(location.protocol)
  )
    return;
  const state = (globalThis.irisPage ||= {});
  const all = (root, selector) => Array.from(root.querySelectorAll(selector));
  const rendered = (el) =>
    el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
    !el.closest("[inert],[hidden],[aria-hidden=true]");
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return (
      r.width &&
      r.height &&
      r.bottom > 0 &&
      r.right > 0 &&
      r.top < innerHeight &&
      r.left < innerWidth &&
      rendered(el)
    );
  };
  const hit = (el, r) =>
    el.contains(
      document
        .elementsFromPoint(
          (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2,
          (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2,
        )
        .find((node) => node !== state.guide?.host),
    );
  function scrollArea(el, word, fraction = 0.75, behavior = "auto") {
    if (word === "scroll to top" || word === "scroll to bottom") {
      el.scrollTo({
        top: word === "scroll to top" ? -el.scrollHeight : el.scrollHeight,
        behavior: "instant",
      });
    } else {
      el.scrollBy({
        top: el.clientHeight * (word === "scroll down" ? fraction : -fraction),
        behavior,
      });
    }
  }
  const isScroll = (word) => /^scroll (up|down|to top|to bottom)$/.test(word);
  if (state.guide && command !== "guide refresh") {
    state.guide.render(command);
    return { text: "Help", keepNotice: true };
  }
  const previous = state.notice;
  const position = (word) =>
    ["first", "second", "third", "fourth", "fifth"].indexOf(word);
  let selectedChoice;
  const ordinal = command.match(
    /^(?:the )?(first|second|third|fourth|fifth)(?: one)?$/,
  );
  if (id === "response") {
    const response = state.response;
    if (!response?.box.isConnected)
      return { text: "Response closed", keepNotice: true };
    if (isScroll(command)) {
      scrollArea(response.box, command);
      return { text: command, keepNotice: true };
    }
    if (!ordinal || !response.choice?.keys[position(ordinal[1])])
      return response.render(command);
    selectedChoice = response.choice;
    response.close();
  }
  if (
    isScroll(command) &&
    previous?.isConnected &&
    previous.scrollHeight > previous.clientHeight
  ) {
    scrollArea(previous, command, 0.75, "smooth");
    return { text: command, keepNotice: true };
  }
  const displayed = previous?.isConnected && previous === state.dialogue?.box;
  previous?.remove();
  const overlays = all(
    document,
    "dialog[open],[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[aria-modal=true],:popover-open",
  ).filter(
    (el) => el !== state.guide?.host && el !== state.hints?.host && visible(el),
  );
  const root =
    overlays.findLast((el) => el.contains(document.activeElement)) ||
    overlays.at(-1) ||
    document.body;
  const blocked = (category, error) => ({ category, error });
  const changed = () =>
    blocked(
      "pane-changed",
      "The pane or focus changed. Name the visible destination again.",
    );
  const pane = state.reveal;
  delete state.reveal;
  if (
    revealed &&
    (pane?.id !== id ||
      pane.root !== root ||
      pane.url !== location.href ||
      pane.focus !== document.activeElement ||
      !root.contains(pane.trigger) ||
      pane.trigger.getAttribute("aria-controls") !== pane.container.id ||
      document.getElementById(pane.container.id) !== pane.container ||
      !visible(pane.container) ||
      !visible(pane.trigger) ||
      !pane.trigger.matches("[aria-expanded=true],[aria-pressed=true]"))
  )
    return changed();
  const notice = (text, error = false) =>
    error ? { error: text } : { text, answer: true };
  // A question owns speech even when it has no validated navigation targets.
  const question = (error, category) => ({ error, category, prompt: true });
  if (isScroll(command)) {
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
    scrollArea(pane, command, 0.75, "smooth");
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
  const namedSection = "section:not([role]):is([aria-label],[aria-labelledby])";
  const landmarks =
    "nav,main,aside,header,footer,dialog,[role=navigation],[role=region],[role=dialog],[role=menu],[role=listbox],[role=tablist],[role=toolbar]";
  // Named sections can identify a pane without replacing the navigation
  // landmark used to group and number controls.
  const panelRoles = "aside,[role=tabpanel],[role=region],[role=complementary]";
  const paneLandmarks = namedSection + "," + panelRoles;
  const headings = "h1,h2,h3,h4,h5,h6,[role=heading]";
  const text = new Map();
  const visibleText = new WeakSet();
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
    visibleText.add(node);
    const owner =
      el.closest(controls + "," + headings + ",[role=status],p,dt,dd") || el;
    if (sensitive.test(node.data))
      tainted.add(el.closest("p,li,tr,dl,label,div,section") || owner);
    text.set(owner, clean((text.get(owner) || "") + " " + node.data));
  }
  // Never assemble a partial accessible name from the visible subset of
  // its references. Missing or hidden words could reverse the action.
  const referencedText = (el, attribute) => {
    const ids = clean(el?.getAttribute(attribute));
    if (!ids) return "";
    const parts = [];
    for (const id of ids.split(/\s+/)) {
      const node = document.getElementById(id);
      if (!node || privateNode(node)) return null;
      const descendants = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
      const words = [];
      for (let child; (child = descendants.nextNode());) {
        if (!child.data.trim()) continue;
        if (!visibleText.has(child) || privateNode(child.parentElement)) {
          // A single hidden reference may repeat the control's own visible
          // text. Never substitute a hidden name or accept a partial match.
          if (
            attribute === "aria-labelledby" &&
            ids === id &&
            text.get(el) &&
            clean(node.textContent) === text.get(el)
          )
            return text.get(el);
          return null;
        }
        words.push(child.data);
      }
      const part = clean(words.join(" "));
      if (!part || part !== clean(node.textContent)) return null;
      parts.push(part);
    }
    return parts.join(" ");
  };
  const label = (el) =>
    clean(
      el?.getAttribute("aria-label") ||
        referencedText(el, "aria-labelledby") ||
        text.get(el) ||
        el?.getAttribute("title"),
    );
  const safe = (s, n = 120) => (sensitive.test(s) ? "" : s.slice(0, n));
  const danger =
    /\b(send|submit|approve|accept|authorize|confirm|delete|remove|discard|destroy|merge|pay|buy|order|purchase|checkout|publish|post|save|apply|upload|download|install|execute|run|close|archive|unsubscribe|sign ?out|log ?out|sign ?in|log ?in|reset|revoke|grant|share|deploy|cancel|reject|enable|disable|block|report|invite|create|new|edit|update|start|stop|commit|push|transfer|allow|deny|disconnect|uninstall|erase|clear|add|join|subscribe)\b/i;
  // Local veto only. Check both inline words split across spans and
  // separate words placed in adjacent elements or references.
  const unsafeReference = (el) => {
    const words = [];
    for (const id of clean(el.getAttribute("aria-labelledby")).split(/\s+/)) {
      const node = document.getElementById(id);
      if (!node) continue;
      if (
        danger.test(norm(node.textContent)) ||
        danger.test(norm(node.getAttribute("aria-label") || ""))
      )
        return true;
      const descendants = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
      for (let child; (child = descendants.nextNode());) words.push(child.data);
    }
    return danger.test(norm(words.join(" ")));
  };
  // Keyboard instructions for reordering can mention both a new position
  // and cancelling the drag. Keep all other action words in the veto scan.
  const descriptionForSafety = (value) => {
    const help = clean(value);
    if (!/\b(drag|dragging|draggable|drop|reorder)\b/i.test(help)) return help;
    return help
      .replace(/\b(in|to) (its|a|the|their) new position\b/gi, "$1 $2 position")
      .replace(/\bpress (?:esc|escape) to cancel(?=[.!?]|$)/gi, "");
  };
  const privateNode = (el) => {
    for (let p = el; p; p = p.parentElement) if (tainted.has(p)) return true;
    return false;
  };
  const closesPane = (value) => /^(hide|collapse)( |$)/.test(norm(value));
  const panelName = (value) =>
    norm(value)
      .replace(/^toggle (.+ )?details$/, "$& panel")
      .replace(/^(?:toggle|show|open|view|hide|expand|collapse) (?:the )?/, "")
      .replace(/\bpane$/, "panel")
      .replace(/^(left|right) side panel$/, "$1 panel");
  const panel = /^(?:(?:[a-z0-9]+) ){0,3}(?:panel|sidebar|drawer)$/;
  const theme = /^(?:dark|light) (?:mode|theme)$/;
  let target = command.replace(
    /^(?:open|show|switch(?: \w+)? to|go to|click|view|select|toggle|expand|turn on|turn off) (?:the )?/,
    "",
  );
  if (/^add /.test(command))
    return notice(
      "I can’t add controls. To navigate, say Iris open followed by a visible label.",
      true,
    );
  // Recompute eligibility for an ordinal using the original request.
  const followup = ordinal && selectedChoice?.opening;
  if (followup) target = selectedChoice.target;
  // Hint setup and execution must use the same generic eligibility.
  // “Show links” does not name a destination called Links.
  const hintScan = command === "show links" || id === "hint";
  const opening =
    !hintScan &&
    (!!followup ||
      /^(open|show|expand|switch to|view|select|go to) /.test(command));
  const controlled = (el) =>
    document.getElementById(el.getAttribute("aria-controls") || "");
  const isPanel = (el) =>
    el?.matches(panelRoles) ||
    (el?.matches(namedSection) &&
      !!(clean(el.getAttribute("aria-label")) ||
        referencedText(el, "aria-labelledby")));
  // An anchor can operate a disclosure. Expansion alone also occurs on
  // ordinary links, so require a role, pane label or explicit relationship.
  const disclosureLink = (el, title, destination) => {
    if (el.matches("[role=button],[role=tab]")) return true;
    const expanded = el.hasAttribute("aria-expanded");
    if (
      expanded &&
      (panel.test(panelName(title)) ||
        /^toggle /i.test(title) ||
        el.hasAttribute("aria-controls"))
    )
      return true;
    if (
      typeof el.href !== "string" ||
      !el.hash ||
      el.href.split("#")[0] !== location.href.split("#")[0]
    )
      return false;
    const fragment = document.getElementById(el.hash.slice(1));
    return (
      !!fragment &&
      (fragment === destination || (expanded && isPanel(fragment)))
    );
  };
  // Some view strips have no tablist. A pressed-state button and its
  // own visible “Close <name>” sibling identify a closable view in a pane.
  const namedPane = (el) =>
    isPanel(el) && panel.test(panelName(label(el).split(":")[0]));
  const pairedView = (el, caption) =>
    el.matches("button,[role=button]") &&
    el.matches("[aria-pressed=true],[aria-pressed=false]") &&
    !el.closest("a,form,[role=switch],[aria-checked]") &&
    !el.hasAttribute("aria-haspopup") &&
    Array.from(el.parentElement.children).some(
      (other) =>
        other !== el &&
        other.matches("button,[role=button]") &&
        visible(other) &&
        !other.closest(excluded) &&
        !privateNode(other) &&
        norm(label(other)) === "close " + norm(caption),
    );
  // A menu beside the views is a place to look, not proof of its contents.
  // Never activate an Add action to discover what it does.
  const chooser = (el) =>
    el.matches("button,[role=button]") &&
    el.matches("[aria-haspopup=menu],[aria-haspopup=true]") &&
    !el.closest("a,form,:disabled,[aria-disabled=true]") &&
    visible(el) &&
    namedPane(el.closest(paneLandmarks)) &&
    /^(add|choose|select|open|show|switch to) (?:a |an |the )?(?:panel |pane )?(?:surface|tab|view)s?$/.test(
      norm(label(el)),
    );
  const viewMenu =
    root.matches("[role=menu]") &&
    all(document, "[aria-expanded=true][aria-haspopup]").some(
      (trigger) => controlled(trigger) === root && chooser(trigger),
    );
  const viewStrips = new Set();
  const items = [];
  const candidates = new Set([...all(root, controls), ...text.keys()]);
  for (const el of candidates) {
    if (el.closest(excluded) || privateNode(el) || !visible(el)) continue;
    const control = el.matches(controls);
    if (!control && el.closest(controls)) continue;
    const rect = el.getBoundingClientRect();
    if (control && !hit(el, rect)) continue;
    const name = control && referencedText(el, "aria-labelledby");
    // An ordinary link has an independently checked URL and visible caption.
    // Incomplete references may veto that link, never supply matching text.
    const captionOnly =
      name === null &&
      el.matches("a[href]:is(:not([role]),[role=link])") &&
      !el.matches(
        "[aria-controls],[aria-expanded],[aria-pressed],[aria-selected],[aria-checked],[aria-haspopup]",
      ) &&
      !el.closest("[role=tablist]") &&
      !!norm(text.get(el) || "") &&
      !panel.test(panelName(text.get(el))) &&
      !/^(toggle|hide|collapse|expand) /i.test(text.get(el));
    const title = control && !captionOnly ? label(el) : text.get(el);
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
    let reason, visibility, preference, paneControl;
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
      const destination = controlled(el);
      const paneRegion = el.closest(paneLandmarks);
      const paneLabel = label(paneRegion);
      const caption = text.get(el) || title;
      const view =
        caption.length <= 150 &&
        (title === caption || title.startsWith(caption + ",")) &&
        namedPane(paneRegion) &&
        pairedView(el, caption);
      if (view) {
        row.label = caption;
        viewStrips.add(el.parentElement.parentElement);
      }
      const menuView =
        viewMenu &&
        title.length <= 150 &&
        el.matches("[role=menuitem]") &&
        !el.matches("[aria-haspopup],[aria-checked],[aria-pressed]");
      // New panel evidence authorizes only a named request, never a
      // contextual model choice or an unrelated toggle command.
      const groupedDestination =
        title.length <= 150 &&
        !toggle &&
        !el.closest("a") &&
        el.matches("button:not([role]),[role=button]") &&
        group?.matches("[role=group]") &&
        namedPane(paneRegion) &&
        paneRegion.contains(group) &&
        /^(open|show|view|switch to) (?:an? |the )?(?:surface|view|pane|panel|tab|page|section|tool|window|destination)s?$/i.test(
          label(group),
        ) &&
        !danger.test(norm(label(group) + " " + paneLabel));
      // Only detach a shortcut suffix with independent keyboard markup.
      // A single trailing letter may otherwise be part of a destination name.
      const suffix =
        (groupedDestination || menuView) && title.match(/\s([a-z])$/i);
      if (suffix) {
        const key = suffix[1].toLowerCase();
        const shortcut = el.querySelector("kbd:last-child");
        if (
          clean(el.getAttribute("aria-keyshortcuts")).toLowerCase() === key ||
          (shortcut && visible(shortcut) && norm(shortcut.textContent) === key)
        )
          row.label = title.slice(0, -2);
      }
      const namedView = groupedDestination || view || menuView;
      const panelButton =
        opening &&
        panelMatch(namedView ? row.label : title) &&
        (menuView || el.matches("button,[role=button],[role=tab]")) &&
        !el.matches("[aria-checked],[role=switch]") &&
        ((namedView && norm(row.label) === target) ||
          el.matches("[role=tab]") ||
          isPanel(destination) ||
          !!el.closest("[role=tablist]") ||
          (!!el.closest("[role=toolbar]") &&
            /\b(panels|panes|views)\b/i.test(
              label(el.closest("[role=toolbar]")),
            )));
      // A pane may append the active title after a colon. Check the
      // requested view's own label, its group and the pane name separately.
      const context = [
        title,
        text.get(el),
        el.title,
        view && group === paneRegion ? "" : row.group,
        view && region === paneRegion ? "" : row.region,
        view ? paneLabel.split(":")[0] : paneLabel,
      ].join(" ");
      const sensitiveContext =
        /\b(permission|access|security|privacy|admin|camera|microphone|location|payment|tracking|sharing|notifications)\b/i.test(
          context,
        );
      visibility =
        (panelButton || panel.test(effect)) &&
        !sensitiveContext &&
        (panelButton ||
          /^(toggle|show|hide|open|expand|collapse) /i.test(title) ||
          el.hasAttribute("aria-expanded") ||
          /^(?:(?:left|right|side|details|main|navigation|information|tools) ){0,3}(?:panel|sidebar|drawer)$/.test(
            effect,
          ));
      preference =
        toggle &&
        theme.test(effect) &&
        effect === target &&
        /^(turn on|turn off|toggle|switch to) /.test(command);
      const link = el.closest("a");
      paneControl = link
        ? disclosureLink(el, title, destination)
        : role !== "link";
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
      const checkDescription = link
        ? paneControl
        : groupedDestination ||
          menuView ||
          panel.test(effect) ||
          toggle ||
          el.matches("[role=tab],[aria-controls],[aria-expanded]") ||
          !!el.closest("[role=tablist],[role=toolbar]");
      // Description text can only veto an action. Reveal matching below
      // independently requires every referenced word to be visible.
      const description = checkDescription
        ? clean(el.getAttribute("aria-describedby"))
            .split(/\s+/)
            .map((id) =>
              descriptionForSafety(document.getElementById(id)?.textContent),
            )
            .join(" ")
        : "";
      if (el.closest("[aria-disabled=true],:disabled")) reason = "disabled";
      else if (name === null && !captionOnly) reason = "incomplete";
      else if (
        el.closest("form") ||
        el.form ||
        el.matches("button[type=submit]") ||
        (captionOnly && unsafeReference(el)) ||
        danger.test(
          norm(
            [
              title,
              text.get(el),
              el.title,
              captionOnly ? el.getAttribute("aria-label") : name,
              checkDescription
                ? descriptionForSafety(el.getAttribute("aria-description"))
                : "",
              description,
            ].join(" "),
          ),
        )
      )
        reason = "action";
      row.navigable =
        !!allowed &&
        (!toggle || visibility || preference) &&
        (!toggle ||
          !/\b(permission|access|security|privacy|admin|camera|microphone|location)\b/i.test(
            context,
          )) &&
        !reason;
      if (!row.navigable && !reason) {
        if (
          (groupedDestination || view) &&
          !sensitiveContext &&
          command.startsWith("click ") &&
          target === norm(row.label)
        )
          reason = "name-required";
        else reason = toggle ? "toggle" : "unverified";
      }
    }
    const identity = JSON.stringify([
      row,
      title,
      el.closest("a")?.href,
      el.getAttribute("aria-controls"),
    ]);
    items.push({
      el, row, rect, group, region, identity, title, reason, visibility, preference,
      paneControl,
    });
  }
  items.sort((a, b) => a.rect.top - b.rect.top || a.rect.left - b.rect.left);
  const chosen = items
    .filter((x) => x.row.navigable !== undefined)
    .slice(0, 80);
  for (const item of items)
    if (chosen.length < 100 && item.row.navigable === undefined)
      chosen.push(item);
  const entries = items.filter((x) => chosen.includes(x));
  // Keep visible row text local. A repeated button can stay in place while
  // the item beside it changes, even when there is no heading.
  const context = new Map();
  for (const { group, row } of entries)
    if (group && row.navigable !== undefined) context.set(group, []);
  for (const { group, row, title } of items)
    if (row.navigable === undefined) context.get(group)?.push(title);
  for (const [group, words] of context) context.set(group, JSON.stringify(words));
  // Undefined means a unique label. Null means indistinguishable duplicates.
  function choiceContext(item) {
    const peers = entries.filter(
      (peer) => peer !== item && peer.row.navigable && peer.row.label === item.row.label,
    );
    if (!peers.length) return;
    const description = context.get(item.group);
    if (!description || peers.some((peer) => context.get(peer.group) === description))
      return null;
    return description;
  }
  function sameChoice(description, item) {
    return description === undefined ||
      (description !== null && description === context.get(item.group) &&
        choiceContext(item) !== null);
  }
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
    entries.map(({ el, identity }) => [identity, label(el)]),
    [...context.values()],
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
  const sameContext = (old) =>
    old &&
    old.url === location.href &&
    old.root === root &&
    old.focus === snapshot.focus;
  const same = (old) =>
    sameContext(old) &&
    old.signature === signature &&
    snapshot.nodes.every((el, i) => old.nodes[i] === el);

  // Screen coordinates and generated group numbers aren't part of identity.
  function liveKey(old, key, byNumber) {
    if (!sameContext(old)) return;
    const original = old.entries[key - 1];
    if (!original?.row.navigable) return;
    const { el, region, group, identity, row } = original;
    const index = entries.findIndex(
      (item) =>
        item.el === el &&
        item.region === region &&
        item.group === group &&
        item.identity === identity,
    );
    if (index < 0) return;
    const current = String(index + 1);
    // Preserve the original regional check for contextual navigation and
    // disclosures when only an outside feed has changed.
    const unchangedRegion = () => {
      if (!region) return false;
      const siblings = (list) => list.filter((item) => item.region === region);
      const before = siblings(old.entries);
      const after = siblings(entries);
      return before.length === after.length && before.every(
        (item, i) =>
          item.el === after[i].el && item.identity === after[i].identity,
      );
    };
    // Remove request wording, never arbitrary words from a destination.
    const disclosure = row.expanded !== undefined;
    const request = disclosure && command.startsWith("click on ")
      ? target.replace(/^on (?:the )?/, "")
      : target.replace(/^(?:jump to|take me to) (?:the )?/, "");
    const subject = request
      .replace(/^(?:me )?(?:the|my) /, "")
      .replace(/ please$/, "")
      .replace(/ (?:in (?:the )?sidebar|now)$/, "");
    const noun =
      /^(thread|folder|tab|page|view|link|button|item|project|chat|conversation|file|section|document|channel)$/;
    const words = subject.split(" ");
    // Include every named region of this kind in either snapshot, even
    // if a second collection has just appeared.
    const collection = (kind) => {
      const matches = (item) =>
        norm(item.row.region || "").endsWith(" " + kind + "s");
      return old.entries.some(matches) || entries.some(matches) ? matches : null;
    };
    const suffix = words.at(-1);
    let inCollection = words.length > 1 && collection(suffix);
    if (noun.test(suffix) || suffix === row.role || inCollection)
      words.pop();
    else if (noun.test(words[0])) {
      inCollection = collection(words.shift());
      if (/^(called|named|about)$/.test(words[0])) words.shift();
    }
    const phrase = words.join(" ");
    if (!byNumber && inCollection && !inCollection(original)) return;

    // A plain collapsed disclosure can be opened by its full name. Its
    // expanded state is part of the identity checked above.
    const openDisclosure = opening || /^(click|jump to|take me to) /.test(command);
    if (
      original.visibility ||
      original.preference ||
      (disclosure &&
        (byNumber || !openDisclosure || row.on !== false || isPanel(controlled(el)))) ||
      el.matches("summary,[aria-pressed],[aria-checked],[role=switch]") ||
      /^toggle( |$)/.test(norm(row.label)) ||
      panel.test(panelName(row.label))
    ) return !byNumber && unchangedRegion() ? current : undefined;
    if (byNumber) {
      if (sameChoice(old.descriptions[key], entries[index])) return current;
      return;
    }

    const matching = (list) => {
      const controls = list.filter(
        (item) => item.row.navigable && (!inCollection || inCollection(item)),
      );
      const name = (item) => norm(item.row.label.split(",")[0]);
      const candidates = [...new Set([request, subject, phrase])].filter(Boolean);
      for (const words of candidates) {
        const exact = controls.filter((item) => name(item) === words);
        if (exact.length) return exact;
      }
      if (disclosure) return [];
      for (const words of candidates) {
        const partial = controls.filter((item) =>
          (" " + name(item) + " ").includes(" " + words + " "),
        );
        if (partial.length) return partial;
      }
      return [];
    };
    const matches = [matching(old.entries), matching(entries)];
    if (matches.every((list) => !list.length))
      return unchangedRegion() ? current : undefined;
    if (matches.every((list) => list.length === 1 && list[0].el === el))
      return current;
  }

  const keys = Object.keys(rows).filter((k) => rows[k].navigable);
  // The guide and direct questions share the same bounded, local action list.
  const isPane = (row) =>
    panel.test(panelName(row.label)) ||
    row.role === "tab" ||
    row.expanded !== undefined;
  const list = (topic) => {
    const regions = new Map();
    for (const k of keys) {
      const row = rows[k];
      if (topic === "panes" && !isPane(row)) continue;
      const region = row.region || "Page";
      const group = row.group?.replace(/^\d+\s*/, "");
      const duplicate = keys.some(
        (other) => other !== k && norm(rows[other].label) === norm(row.label),
      );
      const status =
        row.on !== undefined
          ? row.on
            ? "open"
            : "closed"
          : row.selected
            ? "selected"
            : "";
      const example = "click " + norm(row.label);
      if (!norm(row.label) || danger.test(example)) continue;
      if (!regions.has(region)) regions.set(region, []);
      regions
        .get(region)
        .push(
          (group ? group + " · " : "") +
            "“" +
            example +
            "”" +
            (status ? " · " + status : "") +
            (duplicate ? " · choose by position" : ""),
        );
    }
    return (
      [...regions]
        .map(([region, lines]) => region + "\n" + lines.join("\n"))
        .join("\n\n") || "No eligible " + topic + " in this view."
    );
  };
  if (command === "guide refresh") return list(id);
  if (command === "help" && id !== "hint") {
    const topics = {
      Panes: "",
      Controls: "",
      Navigation:
        "Open a new tab · Next tab · Previous tab · Scroll down · Scroll up\nOpen Library · Click View details · Toggle side panel\nSay Iris before a request to avoid dictation in a field.",
      Dictation:
        "Set focus to Notes · Iris dictate here · Iris clear dictation target\nSpeak in an editor. Start with Dictate for literal text.\nDictating after typing restarts auto-send. Wait or Escape pauses it. Cancel removes recent dictation. Cancel all asks before clearing the field. Say Yes or No. Send it presses Enter once in the focused nonempty editor, even for typed or pasted text.",
      Hints:
        "Iris show links · Click Delta Foxtrot · Cancel\nIris labels controls and text fields for 15 seconds. A field hint only focuses it. Vimium hints are unavailable here.",
      Keyboard:
        "Tab · Hit Tab · Shift Tab · Control C · Control plus Shift P · Alt X · Press F2 · Arrow left · Page down · Space · Backspace\nShortcuts use the Linux keyboard. Enter presses the key directly. Press Enter or Hit Enter requires an unchanged draft.",
      Listening:
        "Microphone check · Iris stop · Hey Iris\nClick the toolbar icon while listening to release the microphone.",
    };
    const host = document.createElement("div");
    host.popover = "manual";
    host.style.cssText =
      "all:initial;position:fixed;inset:0;margin:auto;width:min(460px,94vw);height:fit-content;max-height:96dvh;overflow:hidden;border-radius:14px;background:#241d40;color:white;box-shadow:0 6px 40px #0006";
    const shadow = host.attachShadow({ mode: "closed" });
    const style = document.createElement("style");
    style.textContent =
      "section{display:flex;flex-direction:column;gap:8px;padding:12px;font:16px/1.4 system-ui;max-height:96dvh;box-sizing:border-box}nav{display:grid;grid-template-columns:1fr 1fr;gap:5px}button{background:#49397a;color:white;border:none;border-radius:6px;padding:6px;font:inherit;cursor:pointer}button:hover{background:#6450a0}article{overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere}header{font-weight:bold;color:#83ede1}";
    const original = document.activeElement;
    const box = document.createElement("section"),
      head = document.createElement("header"),
      body = document.createElement("article"),
      nav = document.createElement("nav");
    shadow.append(style, box);
    box.append(head, body, nav);
    let timer;
    const abort = new AbortController();
    function close() {
      clearInterval(timer);
      abort.abort();
      const restore = document.activeElement === host;
      host.remove();
      if (restore && original.isConnected)
        original.focus({ preventScroll: true });
      state.closedAt = Date.now();
      delete state.guide;
    }
    function button(parent, name) {
      const b = document.createElement("button");
      b.textContent = name;
      b.onmousedown = (e) => e.preventDefault();
      b.onclick = () => render(name.toLowerCase());
      parent.append(b);
    }
    let inTopic = false;
    function render(word) {
      if (["close help", "escape", "cancel"].includes(word)) return close();
      if (isScroll(word)) return scrollArea(body, word, 0.8);
      if (word === "pains" || word === "panels") word = "panes";
      const topic = Object.keys(topics).find(
        (name) => name.toLowerCase() === word,
      );
      if (word === "back" && !inTopic) return close();
      if (!topic && word !== "back" && word !== "help") {
        head.textContent = "Iris · Say a topic, Back or Close help";
        return;
      }
      inTopic = !!topic;
      clearInterval(timer);
      head.textContent = "Iris · " + (topic || "Say a topic");
      body.replaceChildren();
      if (!topic) {
        const menu = document.createElement("nav");
        for (const name of Object.keys(topics)) button(menu, name);
        body.append(menu);
      } else if (topics[topic]) body.textContent = topics[topic];
      else {
        const refresh = () => {
          if (!host.isConnected) return close();
          const value = pageCommand("guide refresh", word);
          if (typeof value === "string" && value !== body.textContent)
            body.textContent = value;
        };
        refresh();
        timer = setInterval(refresh, 1000);
      }
      body.scrollTop = 0;
    }
    button(nav, "Back");
    button(nav, "Close help");
    document.addEventListener(
      "keydown",
      (e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          e.stopImmediatePropagation();
          close();
        }
      },
      { capture: true, signal: abort.signal },
    );
    document.body.append(host);
    host.showPopover();
    state.guide = { host, render, close };
    render("help");
    return { text: "Help", keepNotice: true };
  }
  // Panel toggles have a local state summary and are excluded from choices.
  if (/^(panes|panels)$/.test(dialogue?.scope))
    return { text: list("panes"), answer: true };
  if (
    id !== "hint" &&
    !dialogue &&
    /^(which|what|list|show|tell me)\b/.test(command) &&
    /\b(controls|buttons|links|panes|panels)\b/.test(command) &&
    !/^(show links|show hints)$/.test(command)
  )
    return {
      text: list(/\b(panes|panels)\b/.test(command) ? "panes" : "controls"),
      answer: true,
    };
  let selectedKey;
  // Vimium's private hint map is unavailable in this isolated world. Bind
  // spoken pairs to Iris's own eligible DOM nodes, never type hint letters.
  if (command === "show links" && id !== "hint") {
    const alphabet = "dfjkslagh";
    // Leave existing codes stable even with 80 controls and multiple editors.
    const prefixes = alphabet + "bc";
    // Keep editor nodes local and out of descriptive rows and model requests.
    const editors = globalThis.irisHintEditors?.(root) || [];
    const targets = [...keys, ...editors].slice(0, prefixes.length * alphabet.length);
    if (!targets.length)
      return notice("No eligible links, controls or text fields here.", true);
    const map = new Map();
    const host = document.createElement("div");
    host.popover = "manual";
    host.style.cssText =
      "all:initial;position:fixed;inset:0;pointer-events:none";
    const shadow = host.attachShadow({ mode: "closed" });
    const caption = document.createElement("span");
    caption.style.cssText =
      "position:fixed;bottom:8px;right:8px;padding:6px 12px;background:#241d40;color:white;font:15px system-ui;border-radius:6px";
    caption.textContent =
      "Iris hints · Vimium unavailable · Say Click + two phonetic letters or Cancel";
    shadow.append(caption);
    targets.forEach((k, i) => {
      const code =
        prefixes[Math.floor(i / alphabet.length)] +
        alphabet[(i + 1) % alphabet.length];
      const r = typeof k === "string"
        ? entries[k - 1].rect
        : k.getBoundingClientRect();
      const tag = document.createElement("b");
      tag.style.cssText =
        "position:fixed;padding:1px 4px;border:1px solid #241d40;border-radius:4px;color:#241d40;background:#ffeb86;font:bold 15px monospace";
      tag.style.left = Math.max(0, Math.min(innerWidth - 34, r.left)) + "px";
      tag.style.top = Math.max(0, Math.min(innerHeight - 24, r.top)) + "px";
      tag.textContent = code.toUpperCase();
      shadow.append(tag);
      map.set(code, k);
    });
    document.body.append(host);
    host.showPopover();
    const abort = new AbortController();
    const close = () => {
      abort.abort();
      host.remove();
      if (state.hints?.host === host) {
        state.closedAt = Date.now();
        delete state.hints;
      }
    };
    for (const event of [
      "blur",
      "focusin",
      "pointerdown",
      "keydown",
      "visibilitychange",
      "scroll",
      "resize",
      "pagehide",
    ])
      window.addEventListener(event, close, {
        capture: true,
        signal: abort.signal,
      });
    state.hints = { host, close, map, snapshot, caption };
    setTimeout(close, 15000);
    return {
      text: "Vimium hints unavailable. Iris hints active for 15 seconds. Say Click and two phonetic letters.",
      keepNotice: true,
    };
  }
  if (id === "hint") {
    const hints = state.hints;
    if (hints && command === "repeat") {
      hints.caption.textContent = "Say Click and two phonetic letters, or Back";
      return { text: hints.caption.textContent, keepNotice: true };
    }
    hints?.close();
    if (command === "cancel") return { text: "Hints cancelled" };
    const code = command;
    const key = hints?.map.get(code);
    const unavailable = () =>
      notice("Hint unavailable. Say Iris show links again.", true);
    if (!key || !same(hints.snapshot)) return unavailable();
    if (typeof key !== "string") {
      if (!globalThis.irisHintEditors?.(root).includes(key)) return unavailable();
      key.focus({ preventScroll: true });
      return document.activeElement === key
        ? { text: "Focused text field" }
        : unavailable();
    }
    if (!keys.includes(key)) return unavailable();
    selectedKey = key;
    target = norm(rows[key].label);
    command = "click " + norm(rows[key].label);
  }
  // “Show Watch list” and “show List of issues” can name controls.
  // Let normal navigation handle exact matches, including duplicates.
  if (
    dialogue?.scope &&
    !reply &&
    /^show (?!me |a |the list of )/.test(command) &&
    Object.values(rows).some(
      (row) => row.navigable !== undefined && norm(row.label) === target,
    )
  )
    dialogue = null;
  // Only the worker can initiate a dialogue or deliver a selection. A model
  // response may narrow the candidates, but can never activate one here.
  if (dialogue) {
    const eligible = keys.filter((key) => {
      const row = rows[key];
      const el = entries[Number(key) - 1].el;
      const link = el.closest("a");
      return (
        !row.current &&
        !row.selected &&
        row.on === undefined &&
        !el.matches("summary,[aria-pressed],[aria-checked],[role=switch]") &&
        !panel.test(panelName(row.label)) &&
        (!link || link.origin === location.origin)
      );
    });
    // Keep the original control and spoken description even if rows move.
    const choice = (key) => {
      const { el, row, title } = entries[key - 1];
      return {
        key,
        el,
        title,
        description: choiceContext(entries[key - 1]),
        href: el.closest("a")?.href,
        controls: el.getAttribute("aria-controls"),
        text: [row.group?.replace(/^\d+\s*/, ""), row.label]
          .filter(Boolean)
          .join(" · "),
      };
    };
    const currentKey = (option, original) =>
      eligible.find((key) => {
        const item = entries[key - 1];
        return (
          item.el === option.el &&
          item.title === option.title &&
          (same(original) || sameChoice(option.description, item)) &&
          item.el.closest("a")?.href === option.href &&
          item.el.getAttribute("aria-controls") === option.controls
        );
      });
    const present = (options, heading, original = snapshot) => {
      if (!options.length)
        return notice("No matching visible destinations.", true);
      const shown = options.slice(0, 10);
      state.dialogue = { id, options: shown, original };
      return {
        dialogue: Date.now() + 20000,
        answer: true,
        text: [
          heading +
            (shown[0].detail ? " Visible items" : " Visible destinations") +
            (options.length > 10 ? " (first 10)" : ""),
          ...shown.map((option, i) => i + 1 + ". " + option.text),
          "Start saying a number, a label or Cancel within 20 seconds.",
        ].join("\n"),
      };
    };
    if ("answer" in dialogue) {
      const menu = state.dialogue;
      delete state.dialogue;
      if (!displayed || menu?.id !== id)
        return notice(
          "Choices expired or page changed. Ask for a new list.",
          true,
        );
      const { options, original } = menu;
      const words = norm(dialogue.answer).replace(/^switch to /, "");
      const number = words.replace(/^(?:number |option )/, "");
      const names = "one two three four five six seven eight nine ten".split(
        " ",
      );
      const ordinals =
        "first second third fourth fifth sixth seventh eighth ninth tenth".split(
          " ",
        );
      const index = /^\d+$/.test(number)
        ? Number(number) - 1
        : Math.max(
            names.indexOf(number),
            ordinals.indexOf(number.replace(/^the /, "").replace(/ one$/, "")),
          );
      const topic = words.replace(
        /^(?:the )?one (?:about|with|called|for) /,
        "",
      );
      const matches =
        index >= 0 || /^\d+$/.test(number)
          ? options.slice(index, index + 1)
          : options.filter(
              (option) =>
                topic &&
                (" " + norm(option.text) + " ").includes(" " + topic + " "),
            );
      if (matches.length !== 1)
        return present(options, matches.length ? "Which one?" : "No match.", original);
      if (matches[0].detail) return notice(matches[0].detail);
      selectedKey = currentKey(matches[0], original);
      if (!selectedKey)
        return notice("Destination unavailable. Ask for a new list.", true);
      target = norm(rows[selectedKey].label);
      command = "click " + target;
    } else {
      delete state.choice;
      if (reply) {
        const prior = state.snapshot;
        delete state.snapshot;
        if (prior?.id !== id) return;
        if (
          reply[0] === "clarify" &&
          reply[2].startsWith("Haiku unavailable")
        ) {
          const reason = reply[2].replace(
            "Check CLAUDE_API_KEY in ~/.env.",
            "Check Haiku configuration in ~/.env.",
          );
          return notice(
            sensitive.test(reason) ? "Haiku unavailable." : reason,
            true,
          );
        }
        if (reply[0] === "items") {
          const items = reply[2]
            .split(/\r?\n/)
            .filter((line) => line.trim() && !sensitive.test(line))
            .map((line) => {
              const [label, ...detail] = line.split("|");
              return {
                text: label.trim(),
                detail: detail.join("|").trim() || label.trim(),
              };
            })
            .filter((item) => item.text);
          return present(items, "Choose one for details.");
        }
        if (reply[0] !== "choices")
          return notice(
            "Couldn’t identify matching visible destinations.",
            true,
          );
        const proposed = reply[1].split(",").map((k) => k.trim());
        const options = prior.options.filter(
          (option) => proposed.includes(option.key) && currentKey(option, prior),
        );
        return present(options, "Choose one.", prior);
      }
      const scope = norm(dialogue.scope);
      const local = eligible.filter(
        (k) =>
          /^(?:destinations|options|choices|controls)$/.test(scope) ||
          norm(rows[k].region || "").endsWith(" " + scope) ||
          norm(rows[k].label) === scope ||
          rows[k].role + "s" === scope,
      );
      if (local.length) return present(local.map(choice), "Choose one.");
      snapshot.options = eligible.map(choice);
      // Fall through to the bounded contextual lookup, never exact activation.
    }
  }
  const navigate =
    /^(open|show|switch(?: \w+)? to|turn on|turn off|go to|take me to|jump to|view|click|select|expand|toggle|next|previous)\b/.test(
      command,
    );
  function panelMatch(label) {
    const name = panelName(label);
    return (
      name === panelName(target) ||
      (panel.test(name) && name === panelName(target) + " panel")
    );
  }
  function unavailable(reason) {
    const messages = {
      "name-required": "To open that view, say “open " + target + "”.",
      incomplete: "I can’t verify the whole control label. Check it manually.",
      disabled: "That control is disabled. Try again when it is enabled.",
      action: "That control could submit or change data. Review it manually.",
      toggle: "I can’t verify that switch opens a pane. Check it manually.",
      unverified:
        "No navigation role or panel relationship found. Open the control manually.",
    };
    return blocked(reason, messages[reason]);
  }
  function controlsOpenPane(el, row, destination) {
    if (
      !destination ||
      !rendered(destination) ||
      el.matches("[role=tab],[aria-selected],[aria-pressed],[aria-expanded]")
    )
      return false;
    const name =
      clean(destination.getAttribute("aria-label")) ||
      referencedText(destination, "aria-labelledby") ||
      text.get(destination.querySelector(headings));
    const effect = panelName(row.label);
    if (name && [effect, effect + " panel"].includes(panelName(name)))
      return true;
    // Pagination can update a named pane from inside or outside it.
    // A different name requires disclosure evidence on the control.
    return (
      isPanel(destination) &&
      ((!name &&
        !destination.contains(el) &&
        destination.matches("aside,[role=tabpanel],[role=complementary]")) ||
        panel.test(effect) ||
        /^toggle /i.test(row.label)) &&
      !all(root, "[aria-controls]").some(
        (other) => other !== el && controlled(other) === destination,
      )
    );
  }
  function activate(key) {
    if (danger.test(command)) return unavailable("action");
    if (!keys.includes(key) || (!navigate && !ordinal))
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
    const destination = controlled(el);
    const { paneControl } = entries[key - 1];
    // Matching strips action verbs. Recheck the action on the chosen
    // control, including ordinary links and model or ordinal choices.
    if (opening && closesPane(row.label))
      return { text: "That pane is already open" };
    const toggleLabel = /^toggle( |$)/.test(norm(row.label));
    if (
      opening &&
      (paneControl || toggleLabel) &&
      !entries[key - 1].preference &&
      (row.on === true ||
        ((row.selected || row.current) &&
          row.on !== false &&
          (!destination || rendered(destination))) ||
        (el.matches("summary") && el.parentElement.open) ||
        controlsOpenPane(el, row, destination))
    )
      return { text: row.label + " is already open" };
    if (
      opening &&
      toggleLabel &&
      row.on === undefined &&
      (!destination || destination.checkVisibility())
    )
      return blocked(
        "unknown-state",
        "I can’t tell whether this pane is open. Check it before saying toggle.",
      );
    if (
      el.matches("[aria-pressed],[role=switch],[aria-checked]") ||
      (paneControl && panel.test(panelName(row.label)) && row.on !== undefined)
    ) {
      if (
        (!navigate && !followup) ||
        !panelMatch(row.label) ||
        (!opening && !/^(toggle|turn on|turn off|click) /.test(command))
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
  function rememberChoice(keys) {
    state.choice = {
      ...snapshot,
      descriptions: Object.fromEntries(
        keys.map((key) => [key, choiceContext(entries[key - 1])]),
      ),
      keys,
      opening,
      target,
      expires: Date.now() + 12000,
    };
  }
  if (selectedKey) return activate(selectedKey);
  if (!reply) {
    delete state.choice;
    if (ordinal) {
      if (!selectedChoice || Date.now() > selectedChoice.expires)
        return notice("Please name the control again.", true);
      let key = selectedChoice.keys[position(ordinal[1])];
      if (!same(selectedChoice)) key = liveKey(selectedChoice, key, true);
      if (!key) return notice("Please name the control again.", true);
      if (danger.test(selectedChoice.target)) return unavailable("action");
      if (
        followup &&
        rows[key] &&
        panel.test(panelName(rows[key].label)) &&
        !panelMatch(rows[key].label)
      )
        return missingDestination();
      return activate(key);
    }
    if (navigate && !dialogue) {
      const matches = Object.keys(rows).filter((k) => {
        const row = rows[k];
        const el = entries[k - 1].el;
        if (
          row.navigable === undefined ||
          (revealed && !pane.container.contains(el))
        )
          return false;
        return (
          norm(row.label) === target ||
          (panel.test(panelName(row.label)) && panelMatch(row.label)) ||
          (opening &&
            panelMatch(row.label) &&
            (/^(open|show|expand|view|toggle|hide|collapse) /i.test(row.label) ||
              el.matches(
                "[role=tab],[aria-expanded],[aria-controls],[aria-pressed]",
              ))) ||
          (/^switch /.test(command) && norm(row.label.split(",")[0]) === target)
        );
      });
      const eligible = matches.filter((k) => rows[k].navigable);
      const literal = eligible.filter((k) => norm(rows[k].label) === target);
      const exact = literal.length ? literal : eligible;
      if (!exact.length && matches.length) {
        if (
          opening &&
          matches.some(
            (k) =>
              entries[k - 1].reason === "unverified" &&
              closesPane(rows[k].label),
          )
        )
          return { text: "That pane is already open" };
        return unavailable(entries[matches[0] - 1].reason);
      }
      if (exact.length === 1) return activate(exact[0]);
      if (exact.length > 1) {
        rememberChoice(exact);
        return question(
          "Which one? Say “the first one” or “the second one” in screen order.",
          "ambiguous",
        );
      }
      if (revealed)
        return blocked(
          "pane-missing",
          "The pane opened without a matching control. Check its labels and try again.",
        );
      if (opening && target && !danger.test(command)) {
        // Only use an explicit destination list on a visible disclosure.
        // Hidden descendants never supply labels or authorize a click.
        const listed = Object.keys(rows).filter((k) => {
          const el = entries[k - 1].el;
          const container = controlled(el);
          return (
            rows[k].on === false &&
            !closesPane(rows[k].label) &&
            panel.test(panelName(rows[k].label)) &&
            el.matches("button,[role=button]") &&
            !el.closest("a,[aria-checked],[role=switch]") &&
            container &&
            root.contains(container) &&
            !container.checkVisibility() &&
            [
              el.title,
              el.getAttribute("aria-description"),
              referencedText(el, "aria-describedby"),
            ].some(
              (list) =>
                list &&
                !sensitive.test(list) &&
                list.split(/[,;:|]/).some((part) => norm(part) === target),
            )
          );
        });
        const parents = listed.filter(
          (k) => rows[k].navigable && entries[k - 1].visibility,
        );
        if (listed.length && !parents.length)
          return unavailable(entries[listed[0] - 1].reason || "unverified");
        if (parents.length > 1)
          return blocked(
            "pane-ambiguous",
            "Several panes list that destination. Say open followed by a pane label.",
          );
        if (parents.length === 1) {
          const trigger = entries[parents[0] - 1].el;
          state.reveal = {
            id,
            root,
            focus: snapshot.focus,
            url: snapshot.url,
            trigger,
            container: controlled(trigger),
          };
          trigger.click();
          return { reveal: true };
        }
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
    if (!entries.length)
      return notice("No visible controls or readable text.", true);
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
    if (verb !== "open") return;
    key = liveKey(prior, key, false);
    if (!key) return notice("Page changed. Please name the control again.", true);
  }
  function missingDestination() {
    // A missing pane type or side can explain a near match. Offer the
    // exact command without authorizing a click or an ordinal shortcut.
    const action = opening ? "open" : command.match(/^(toggle|click) /)?.[1];
    if (action && target && !danger.test(target)) {
      const names = keys
        .filter((k) => {
          const { el, visibility } = entries[k - 1];
          return visibility && !el.closest("a") && !closesPane(rows[k].label);
        })
        .map((k) => panelName(rows[k].label))
        .filter(
          (name) =>
            panel.test(name) &&
            name !== target &&
            (name.replace(/ (panel|sidebar|drawer)$/, "") === target ||
              name.replace(/^(left|right) /, "") === target),
        );
      const commands = [...new Set(names)].map(
        (name) => "“" + action + " " + name + "”",
      );
      if (commands.length)
        return blocked(
          commands.length > 1 ? "ambiguous" : "name-required",
          (commands.length > 1 ? "Which pane? Say " : "Say ") +
            commands.join(" or ") + ".",
        );
    }
    const menus = entries.filter(
      ({ el, row }) =>
        row.expanded === false && viewStrips.has(el.parentElement) && chooser(el),
    );
    return blocked(
      "destination-hidden",
      menus.length === 1
        ? "I can’t locate that destination. Check the “" +
          menus[0].row.label +
          "” menu, then say open followed by a listed view."
        : "I can’t locate that destination. Reveal it manually, then name a visible control.",
    );
  }
  if (verb === "open") {
    if (
      Object.hasOwn(rows, key) &&
      (chooser(entries[key - 1].el) ||
        (panel.test(panelName(rows[key].label)) &&
          panelName(rows[key].label) !== panelName(target)))
    )
      return missingDestination();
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
    if (duplicates.length === 1) return activate(key);
    if (navigate) rememberChoice(duplicates);
    return question("Multiple controls match. Please specify their position.");
  }
  if (verb === "clarify" && !note.startsWith("Haiku unavailable")) {
    const options = keys.filter((k) =>
      key
        .split(",")
        .map((s) => s.trim())
        .includes(k),
    );
    if (
      navigate &&
      (options.length < 2 ||
        options.some(
          (k) => panel.test(panelName(rows[k].label)) && !panelMatch(rows[k].label),
        )) &&
      !note.startsWith("Haiku unavailable")
    ) {
      return missingDestination();
    }
    if (!note || sensitive.test(note))
      return notice("Please repeat the request.", true);
    if (navigate && options.length > 1) rememberChoice(options);
    return question(note);
  }
  return notice(
    (!sensitive.test(note) && note) || "Please repeat the request.",
    verb !== "answer",
  );
}

// Inject separately so browser and microphone feedback needs no page scan.
function showNotice(text, brief, responseId, prompt) {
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
  box.append(close, "Iris · " + text);
  document.body.append(box);
  box.showPopover();
  state.notice = box;
  close.onmousedown = (event) => event.preventDefault();
  if (responseId && state.dialogue?.id === responseId) {
    state.dialogue.box = box;
    close.onclick = () => {
      box.remove();
      if (state.dialogue?.box !== box) return;
      state.closedAt = Date.now();
      delete state.dialogue;
      chrome.runtime
        .sendMessage({ dismissedDialogue: responseId })
        .catch(() => {});
    };
    return true;
  }
  const timeout = brief
    ? 3000
    : Math.max(12000, text.split(/\s+/).length * 400);
  let timer;
  const dismiss = () => {
    clearTimeout(timer);
    box.remove();
    if (state.response?.box === box) {
      state.closedAt = Date.now();
      delete state.response;
    }
  };
  close.onclick = dismiss;
  if (responseId) {
    const choice = state.choice?.id === responseId ? state.choice : null;
    delete state.choice;
    const hint = document.createElement("div");
    box.insertBefore(hint, close.nextSibling);
    state.response = {
      box,
      choice,
      close: dismiss,
      render(word) {
        if (!word) return { text: "Listening", keepNotice: true };
        if (["back", "cancel", "close", "escape"].includes(word)) {
          dismiss();
          return { text: "Response closed", keepNotice: true };
        }
        hint.textContent = choice
          ? "Say first, second or Back."
          : prompt
            ? "Say Back, then repeat the full request."
            : "Say Scroll down, Scroll up or Back.";
        box.scrollTop = 0;
        return { text: hint.textContent, keepNotice: true };
      },
    };
  }
  const resume = () => {
    clearTimeout(timer);
    timer = setTimeout(dismiss, timeout);
  };
  box.onpointerenter = () => clearTimeout(timer);
  box.onpointerleave = resume;
  resume();
  return true;
}

function hintLetters(phrase) {
  const words =
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu alfa juliett whisky".split(
      " ",
    );
  const pair = phrase?.match(/^click (\w+) (\w+)$/);
  return (
    pair &&
    pair.slice(1).every((w) => words.includes(w)) &&
    pair[1][0] + pair[2][0]
  );
}
