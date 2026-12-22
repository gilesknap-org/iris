// Chrome serializes this function into the focused document's isolated world.
// Keep DOM identities, destinations and the full validation record in that world.
function pageCommand(command, id, reply, dialogue, revealed, routeSteps, visual, wording) {
  const interrupted = (error) => ({ outcome: "interrupted", error, category: "page-interrupted" });
  if (reply && document.hidden)
    return interrupted("Page hidden. Return to the tab and repeat the request.");
  if (reply && !document.hasFocus())
    return interrupted("Page lost focus. Refocus it and repeat the request.");
  if (
    !document.hasFocus() ||
    document.hidden ||
    !/^https?:$/.test(location.protocol)
  )
    return;
  const state = (globalThis.irisPage ||= {});
  const modelReply = reply && id !== "guide select";
  const routingReply = reply?.[0] === "stop";
  const resuming = reply?.[0] === "resume";
  const prior = resuming ? state.dialogue?.original : state.snapshot;
  if (modelReply && prior?.id !== id)
    return interrupted("Page request expired or was replaced. Repeat the request.");
  const sensitive =
    /(password|passphrase|pass[ -]?code|security.code|\b(cvv|otp)\b|secret|credential|private[ _-]?key|api[ _-]?key|token\b|bearer\s|authorization|one.time.code|verification.code|recovery.code|seed phrase|cookie\s*[:=]|\bpin\b|\bsk[-_]|gh[pousr]_|github_pat_|AKIA|xox[baprs]-|https?:\/\/|[\w+/=-]{24,}|\d{6,}|(?:\d[ -]?){13,})/i;
  const notice = (text, error = false) =>
    error ? { error: text } : { text, answer: true };
  // A host failure describes the request, even if the view has since changed.
  if (modelReply) delete state.snapshot;
  if (modelReply && reply[0] === "clarify" && reply[2].startsWith("Haiku unavailable")) {
    const reason = reply[2].replace(
      "Check CLAUDE_API_KEY in ~/.env.",
      "Check Haiku configuration in ~/.env.",
    );
    return notice(sensitive.test(reason) ? "Haiku unavailable." : reason, true);
  }
  const all = (root, selector) => Array.from(root.querySelectorAll(selector));
  const parent = (el) => el.assignedSlot || el.parentElement || el.getRootNode().host;
  // Follow the composed tree, including light DOM assigned to a shadow slot.
  function contains(ancestor, node) {
    for (; node; node = parent(node)) if (node === ancestor) return true;
    return false;
  }
  function closest(el, selector) {
    for (; el; el = parent(el)) if (el.matches(selector)) return el;
    return null;
  }
  const roots = [document];
  for (const tree of roots)
    for (const el of all(tree, "*"))
      if (el.shadowRoot) roots.push(el.shadowRoot);
  const rendered = (el) =>
    el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
    !closest(el, "[inert],[hidden],[aria-hidden=true]");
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
  function atPoint(x, y) {
    const top = (tree) => tree.elementsFromPoint(x, y).find((el) => el !== state.guide?.host);
    let node = top(document);
    while (node?.shadowRoot) {
      // A slotted text hit can retarget elementFromPoint to the host.
      const child = top(node.shadowRoot);
      if (!child || child.getRootNode() !== node.shadowRoot) break;
      node = child;
    }
    return node;
  }
  const hit = (el, r) => contains(el, atPoint(
    (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2,
    (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2,
  ));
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
  function scrollPage(el, keepNotice = false) {
    const before = el.scrollTop;
    scrollArea(el, command, 0.75, dialogue?.verifyScroll ? "instant" : "smooth");
    const scrolled = command === "scroll down" ? el.scrollTop > before : el.scrollTop < before;
    return { text: command, keepNotice, scrolled };
  }
  const isScroll = (word) => /^scroll (up|down|to top|to bottom)$/.test(word);
  if (state.guide && command !== "guide refresh" && id !== "guide select") {
    if (routingReply) return interrupted("Help opened. Repeat the request after closing it.");
    state.guide.render(command);
    return { text: "Help", keepNotice: true };
  }
  const previous = state.notice;
  const position = (word) =>
    ["first", "second", "third", "fourth", "fifth"].indexOf(word);
  function choiceIndex(words) {
    const number = words.replace(/^(?:number |option )/, "");
    const names = "one two three four five six seven eight nine ten".split(
      " ",
    );
    const ordinals =
      "first second third fourth fifth sixth seventh eighth ninth tenth".split(
        " ",
      );
    return /^\d+$/.test(number)
      ? Number(number) - 1
      : Math.max(
          names.indexOf(number),
          ordinals.indexOf(number.replace(/^the /, "").replace(/ one$/, "")),
        );
  }
  let selectedChoice, choiceNumber;
  let ordinal = /^(?:the )?(first|second|third|fourth|fifth)(?: one)?$/.test(
    command,
  );
  if (id === "response") {
    const response = state.response;
    if (!response?.box.isConnected)
      return { text: "Response closed", keepNotice: true };
    if (isScroll(command)) {
      scrollArea(response.body, command);
      return { text: command, keepNotice: true };
    }
    // A spoken prefix is part of the reply, never a new navigation verb.
    command = command.replace(/^switch to /, "");
    choiceNumber = choiceIndex(command);
    if (!response.choice?.keys[choiceNumber])
      return response.render(command);
    selectedChoice = response.choice;
    ordinal = true;
    response.close();
  }
  const noticeBody = previous?.isConnected && state.noticeBody;
  if (isScroll(command) && noticeBody && noticeBody.scrollHeight > noticeBody.clientHeight)
    return scrollPage(noticeBody, true);
  const displayed = previous?.isConnected && previous === state.dialogue?.box;
  if (id !== "route" && !routingReply) previous?.remove();
  const overlays = roots.flatMap((tree) => all(
    tree,
    "dialog[open],[role=dialog],[role=alertdialog],[role=menu],[role=listbox],[aria-modal=true],:popover-open",
  )).filter(
    (el) =>
      el !== state.learning?.host &&
      el !== state.guide?.host &&
      el !== state.hints?.host &&
      visible(el),
  );
  let focus = document.activeElement;
  while (focus?.shadowRoot?.activeElement) focus = focus.shadowRoot.activeElement;
  const root =
    overlays.findLast((el) => contains(el, focus)) ||
    overlays.at(-1) ||
    document.body;
  const blocked = (category, error) => ({ outcome: "blocked", category, error });
  const changed = () => ({
    outcome: "uncertain",
    category: "pane-changed",
    error: "The pane or focus changed. Name the visible destination again.",
  });
  const localNavigation = (words) =>
    /^(open|show|switch(?: \w+)? to|turn on|turn off|go to|take me to|jump to|view|click|choose|select|expand|toggle|next|previous)\b/.test(
      words,
    );
  // Only an explicitly addressed contextual request can extend navigation
  // beyond the local grammar. Keep that intent on numbered selections.
  const contextual = wording === "context" || selectedChoice?.contextual ||
    (wording && /^(?:can|could|would|will) you /.test(command)) ||
    ((modelReply || visual === "inspect" || resuming) && prior?.contextual);
  const isNavigation = (words) => contextual || localNavigation(words);
  const readOnly = dialogue
    ? reply?.[0] === "items" || reply?.[0] === "clarify" ||
      (reply?.[0] === "choices" && !reply[1].trim())
    : !isNavigation(command) && reply?.[0] === "clarify";
  if (modelReply && !readOnly && reply[0] !== "point") {
    // The worker has pinned this reply to its original tab and document.
    if (!dialogue && reply[0] === "answer")
      return notice((!sensitive.test(reply[2]) && reply[2]) || "Please repeat the request.");
    if (prior.url !== location.href)
      return interrupted("Address changed. Check the page and repeat the request.");
    const offering = dialogue || (reply[0] === "clarify" && reply[1]);
    if (!offering && prior.focus !== focus)
      return interrupted("Focus changed. Refocus the page and repeat the request.");
    if (prior.root !== root)
      return interrupted("Active pane changed. Check the page and repeat the request.");
  }
  // A local routing reply needs only the original page context checks.
  // Do not rerun command resolution or disturb a pending pane or choice.
  if (routingReply) return { outcome: "validated" };
  const pane = state.reveal;
  delete state.reveal;
  if (
    revealed &&
    (pane?.id !== id ||
      pane.root !== root ||
      pane.url !== location.href ||
      pane.focus !== focus ||
      !contains(root, pane.trigger) ||
      pane.trigger.getAttribute("aria-controls") !== pane.container.id ||
      pane.trigger.getRootNode().getElementById(pane.container.id) !== pane.container ||
      !visible(pane.container) ||
      !visible(pane.trigger) ||
      !pane.trigger.matches("[aria-expanded=true],[aria-pressed=true]"))
  )
    return changed();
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
    return scrollPage(pane);
  }

  // Filter before clipping. Never inspect field values, code blocks or URLs for model context.
  const excluded =
    "input,textarea,select,[contenteditable]:not([contenteditable=false]),[role=textbox],[role=searchbox],pre,code,kbd,samp,script,style,[autocomplete],form:has(input[type=password])";
  const clean = (s) => s?.replace(/\s+/g, " ").trim() || "";
  const norm = (s) => clean(s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " "));
  if (sensitive.test(command)) return { outcome: "blocked", error: "Sensitive request withheld" };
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
  function* textNodes() {
    for (const scope of roots) {
      const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
      for (let node; (node = walker.nextNode());) yield node;
    }
  }
  const tainted = new Set();
  for (const node of textNodes()) {
    if (!node.data.trim() || !contains(root, node)) continue;
    const origin = parent(node);
    // A slot has no layout box. Test its painted text against the enclosing
    // control while retaining the slot's own visibility and exclusions.
    const el = closest(origin, ":not(slot)");
    if (!el || closest(origin, excluded) || !visible(el) ||
        closest(origin, "[inert],[hidden],[aria-hidden=true]")) continue;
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
      closest(el, controls + "," + headings + ",[role=status],p,dt,dd") || el;
    if (sensitive.test(node.data))
      tainted.add(closest(el, "p,li,tr,dl,label,div,section") || owner);
    text.set(owner, clean((text.get(owner) || "") + " " + node.data));
  }
  // Never assemble a partial accessible name from the visible subset of
  // its references. Missing or hidden words could reverse the action.
  const referencedText = (el, attribute) => {
    const ids = clean(el?.getAttribute(attribute));
    if (!ids) return "";
    const parts = [];
    for (const id of ids.split(/\s+/)) {
      const node = el.getRootNode().getElementById(id);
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
      const node = el.getRootNode().getElementById(id);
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
    for (let p = el; p; p = parent(p)) if (tainted.has(p)) return true;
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
  // A number chooses the control. The original request determines its action.
  const request = (selectedChoice?.command || command).replace(
    /^(?:(?:can|could|would|will) you )?(?:please )?/, "",
  );
  const unsupportedClose = closesPane(request) ||
    /^(?:dismiss |minimi[sz]e |shut |turn .+ off$|put .+ away$)/.test(request);
  const stateRequest = /^(toggle|turn on|turn off) /.test(request);
  // A recorded label is already normalized. Its leading article may be
  // part of the name, even though spoken requests allow an optional one.
  let target = id === "route" && routeSteps ? routeSteps.at(-1)[2] : request.replace(
    /^(?:open|show|switch(?: \w+)? to|go to|click|view|choose|select|toggle|expand|turn on|turn off) (?:the )?/,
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
    (!!followup || (contextual && !stateRequest && !unsupportedClose && !request.startsWith("click ")) ||
      /^(open|show|expand|switch to|view|choose|select|go to) /.test(command));
  // These contextual requests also ask to open, even without a local name.
  const wantsOpen = opening || /^(jump to|take me to) /.test(selectedChoice?.command || command);
  const controlled = (el) =>
    el.getRootNode().getElementById(el.getAttribute("aria-controls") || "");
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
  // A title can describe an action without performing it. Query and
  // fragment links can operate the current page, even without ARIA state.
  function documentTarget(el) {
    if (el.matches("[aria-expanded],[aria-pressed],[aria-checked],[aria-haspopup]"))
      return false;
    const tab = el.matches("[role=tab]");
    if (el.hasAttribute("aria-controls"))
      return tab && !!controlled(el)?.matches("[role=tabpanel]");
    if (!el.matches("a[href]")) return tab;
    return (tab || el.matches(":not([role]),[role=link]")) &&
      el.origin === location.origin && el.pathname !== location.pathname;
  }
  // Some view strips have no tablist. A pressed-state button and its
  // own visible “Close <name>” sibling identify a closable view in a pane.
  const namedPane = (el) =>
    isPanel(el) && panel.test(panelName(label(el).split(":")[0]));
  const pairedView = (el, caption) =>
    el.matches("button,[role=button]") &&
    el.matches("[aria-pressed=true],[aria-pressed=false]") &&
    !closest(el, "a,form,[role=switch],[aria-checked]") &&
    !el.hasAttribute("aria-haspopup") &&
    Array.from(el.parentNode.children).some(
      (other) =>
        other !== el &&
        other.matches("button,[role=button]") &&
        visible(other) &&
        !closest(other, excluded) &&
        !privateNode(other) &&
        norm(label(other)) === "close " + norm(caption),
    );
  // A menu beside the views is a place to look, not proof of its contents.
  // Only a reviewed route may open a known view chooser.
  const chooser = (el) =>
    el.matches("button,[role=button]") &&
    el.matches("[aria-haspopup=menu],[aria-haspopup=true]") &&
    !closest(el, "a,form,:disabled,[aria-disabled=true]") &&
    visible(el) &&
    namedPane(closest(el, paneLandmarks)) &&
    /^(add|choose|select|open|show|switch to) (?:a |an |the )?(?:panel |pane )?(?:surface|tab|view)s?$/.test(
      norm(label(el) || (id === "route" && el.innerText) || ""),
    );
  const menuTriggers = root.matches("[role=menu]")
    ? all(document, "[aria-expanded=true][aria-haspopup]").filter(
        (trigger) => controlled(trigger) === root && chooser(trigger),
      )
    : [];
  const viewMenu = menuTriggers.length === 1;
  const viewStrips = new Set();
  const scope = dialogue?.scope || (dialogue && state.dialogue?.scope);
  const listScope = scope && norm(scope)
    .replace(/ and let me choose a number(?: to select one of them)?$/, "");
  const collection = listScope && listScope
    .replace(/ (?:in|on|from) (?:the )?(?:left |right )?(?:hand )?(?:pane|panel|sidebar)$/, "");
  // A pane may have only a visible heading, including across an open
  // shadow boundary. Don't infer a pane name from a card or multiple titles.
  const wrappers = "section,nav,[role=navigation]";
  const collectionAreas = panelRoles + "," + wrappers;
  const explicitName = "[aria-label],[aria-labelledby],[title]";
  const paneHeadings = new Map();
  if (collection) {
    for (const [heading, title] of text) {
      if (!heading.matches(headings) || closest(heading, controls)) continue;
      const area = closest(heading, collectionAreas + "," + groups);
      if (!area?.matches(collectionAreas) || area.matches(explicitName))
        continue;
      const matches = !paneHeadings.has(area) && !privateNode(heading) &&
        title.length <= 60 && clean(heading.textContent) === title &&
        norm(safe(title)) === collection;
      paneHeadings.set(area, matches ? title : "");
    }
  }
  function headedCollection(el) {
    // Loose text such as an item count doesn't name a section. Stop at
    // its own heading (even an ambiguous one), explicit name or pane.
    for (let area = closest(el, collectionAreas); area;
         area = closest(parent(area), collectionAreas)) {
      if (paneHeadings.has(area)) return paneHeadings.get(area) ? area : null;
      if (area.matches(explicitName) || area.matches(panelRoles)) break;
    }
  }
  const noun =
    /^(thread|folder|tab|page|view|link|button|item|project|chat|conversation|file|section|document|channel)$/;
  function rowAction(title) {
    const name = norm(title);
    if (/^(details|more info|learn more|continue)$/.test(name)) return true;
    const action = name.match(/^(open|view|show|read|see|go to|toggle)(?: (.+))?$/);
    return action && (!action[2] || noun.test(action[2]) ||
      /^(details|more|more info|record|profile|article|order|post|book|message)$/.test(action[2]));
  }
  const groupSizes = new Map();
  const members = new Map();
  const items = [];
  // Only a trusted demonstration can establish a different destination.
  // Replay and ordinary commands still require the requested label.
  const observing = id === "route" && !routeSteps;
  const candidates = new Set([
    ...roots.flatMap((tree) => all(tree, controls)).filter((el) => contains(root, el)),
    ...text.keys(),
  ]);
  for (const el of candidates) {
    if (closest(el, excluded) || privateNode(el) || !visible(el)) continue;
    const control = el.matches(controls);
    if (!control && closest(el, controls)) continue;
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
      !closest(el, "[role=tablist]") &&
      !!norm(text.get(el) || "") &&
      !panel.test(panelName(text.get(el))) &&
      !/^(toggle|hide|collapse|expand) /i.test(text.get(el));
    const title = control && !captionOnly ? label(el) : text.get(el);
    if (!title || sensitive.test(title) || sensitive.test(text.get(el) || ""))
      continue;
    const region = closest(el, landmarks);
    const group = closest(el, groups);
    const role = el.matches(headings)
      ? "heading"
      : el.matches("a")
        ? "link"
        : el.getAttribute("role") || el.localName;
    if (!/^[a-z]{1,20}$/.test(role) || sensitive.test(role)) continue;
    let reason, visibility, preference, paneControl, kind, tabTitle;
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
      const paneRegion = closest(el, paneLandmarks);
      const paneLabel = label(paneRegion);
      const headed = paneHeadings.size && headedCollection(el);
      if (headed) row.region = (row.region || "region") + " " + paneHeadings.get(headed);
      if (collection) {
        if (headed) members.set(el, headed);
        else if (norm(row.region || "").endsWith(" " + collection)) members.set(el, region);
        else if (norm(safe(paneLabel)) === collection) members.set(el, paneRegion);
      }
      const caption = text.get(el) || title;
      const view =
        caption.length <= 150 &&
        (title === caption || title.startsWith(caption + ",")) &&
        namedPane(paneRegion) &&
        pairedView(el, caption);
      if (view) {
        row.label = caption;
        viewStrips.add(el.parentNode.parentNode);
      }
      const menuView =
        viewMenu &&
        title.length <= 150 &&
        el.matches("[role=menuitem]") &&
        !el.matches("[aria-haspopup],[aria-checked],[aria-pressed]");
      // Use the pane and group to distinguish view buttons from ordinary actions.
      const groupedDestination =
        title.length <= 150 &&
        !toggle &&
        !closest(el, "a") &&
        el.matches("button:not([role]),[role=button]") &&
        group?.matches("[role=group]") &&
        namedPane(paneRegion) &&
        contains(paneRegion, group) &&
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
      const observedView = observing && title.length <= 150 &&
        (namedView || role === "tab") && !!norm(row.label);
      // A toolbar or tablist can contain settings alongside view selectors.
      // The container alone only supports an exact request.
      const toolbar = closest(el, "[role=toolbar]");
      const viewToolbar = toolbar && /\b(panels|panes|views)\b/i.test(label(toolbar));
      const themeLabel = role === "button" && /\b(dark|light) (mode|theme)\b/.test(effect);
      // Ordinary tabs and aria-controls buttons already qualify below.
      // Marking them as pane toggles would require an unchanged region
      // even when a separate clock ticks. Pressed settings need independent
      // evidence of a view or disclosure, beyond aria-controls alone.
      const viewToggle = toggle && (role === "tab" ||
        (isPanel(destination) && row.expanded !== undefined));
      const semanticView = (!themeLabel || (observing && (view || groupedDestination))) &&
        (observedView || (id !== "route" && (namedView || viewToggle)));
      const panelButton =
        wantsOpen &&
        (semanticView || panelMatch(namedView ? row.label : title)) &&
        (menuView || el.matches("button,[role=button],[role=tab]")) &&
        !el.matches("[aria-checked],[role=switch]") &&
        ((namedView && (semanticView || norm(row.label) === target)) ||
          el.matches("[role=tab]") ||
          isPanel(destination) ||
          !!closest(el, "[role=tablist]") ||
          viewToolbar);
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
      const sensitiveArea =
        /\b(permission|access|security|privacy|admin|camera|microphone|location|payment|tracking|sharing|notifications)\b/i;
      const sensitiveContext = sensitiveArea.test(context);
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
        /^(turn on|turn off|toggle|switch to) /.test(request);
      const link = closest(el, "a");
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
          !!closest(el, "nav,[role=navigation],[role=tablist]") ||
          /^(open|view|show|go to|toggle|details|more info)\b/i.test(title);
      const checkDescription = link
        ? paneControl
        : groupedDestination ||
          menuView ||
          panel.test(effect) ||
          toggle ||
          el.matches("[role=tab],[aria-controls],[aria-expanded]") ||
          !!closest(el, "[role=tablist],[role=toolbar]");
      // Description text can only veto an action. Reveal matching below
      // independently requires every referenced word to be visible.
      const description = checkDescription
        ? clean(el.getAttribute("aria-describedby"))
            .split(/\s+/)
            .map((id) =>
              descriptionForSafety(el.getRootNode().getElementById(id)?.textContent),
            )
            .join(" ")
        : "";
      // A tab's visible name describes its content. Require a tab strip
      // or tabpanel and keep independent warnings and links in the veto.
      tabTitle = id !== "route" && wantsOpen && role === "tab" && !link && documentTarget(el) &&
        (destination || closest(el, "[role=tablist]")) &&
        !closest(parent(el), controls + ",[role=form]") &&
        title === text.get(el) && (!name || name === title);
      if (closest(el, "[aria-disabled=true],:disabled")) reason = "disabled";
      else if (name === null && !captionOnly) reason = "incomplete";
      else if (
        closest(el, "form") ||
        el.form ||
        el.matches("button[type=submit]") ||
        (captionOnly && unsafeReference(el)) ||
        danger.test(
          norm(
            [
              tabTitle ? "" : title,
              tabTitle ? "" : text.get(el),
              tabTitle && el.title === title ? "" : el.title,
              tabTitle ? "" : captionOnly ? el.getAttribute("aria-label") : name,
              checkDescription
                ? descriptionForSafety(el.getAttribute("aria-description"))
                : "",
              description,
            ].join(" "),
          ),
        )
      )
        reason = "action";
      // A theme button can also have aria-controls. Keep the name
      // requirement for that setting without restricting other navigation.
      const toolbarTheme = toolbar && themeLabel;
      row.navigable =
        !!allowed &&
        (!toggle || visibility || preference) &&
        (!toolbarTheme || preference || panelMatch(row.label) ||
          norm(command) === norm(row.label)) &&
        (!toggle ||
          !/\b(permission|access|security|privacy|admin|camera|microphone|location)\b/i.test(
            context,
          )) &&
        !reason;
      // Only return live elements to the in-document route runner. A menu
      // disclosure may say "Add a view", but no other Add action qualifies.
      if (
        id === "route" && !sensitiveContext && !link && !el.form &&
        !closest(el, "form,[aria-disabled=true],:disabled,[aria-checked]") &&
        !el.matches("[type=submit],[type=reset],[role=switch],[formaction],[form]") &&
        !closest(el, "[role=form],[role=switch],[role=checkbox],[role=radio]") &&
        name !== null && !unsafeReference(el) &&
        !danger.test(norm(description)) &&
        !sensitiveArea.test(
          description + " " + el.getAttribute("aria-description"),
        )
      ) {
        if (chooser(el) && /^(true|false)$/.test(el.getAttribute("aria-expanded")) &&
            !danger.test(norm([el.title, el.getAttribute("aria-description")].join(" "))) &&
            !danger.test(norm(el.textContent).replace(/^add /, "")))
          kind = "chooser";
        else if (row.navigable && visibility && !danger.test(norm(context)) &&
                 !danger.test(norm(el.textContent)) &&
                 !closesPane(title)) {
          if (menuView) kind = "menu";
          else if (groupedDestination) kind = "group";
          else if (view) kind = "view";
          else if (role === "tab") kind = "tab";
          else if (role === "button" && panel.test(effect) && row.on !== undefined &&
                   !el.hasAttribute("aria-haspopup")) kind = "pane";
        }
      }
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
    // A labelled control can display a ticking status. Choices bind to
    // its name and destination. Direct proposals also bind to the caption.
    const destination = [
      title,
      closest(el, "a")?.href,
      el.getAttribute("aria-controls"),
    ];
    const identity = JSON.stringify([row, ...destination]);
    if (group && row.navigable) groupSizes.set(group, (groupSizes.get(group) || 0) + 1);
    const choiceIdentity = control &&
      // A trailing number can identify a different landmark.
      JSON.stringify([{ ...row, group: undefined, focused: undefined }, ...destination]);
    items.push({
      choiceIdentity, heading: row.group,
      el, row, rect, group, region, identity, title, reason, visibility, preference,
      paneControl, kind, tabTitle, caption: text.get(el),
    });
  }
  if (id === "route") {
    if (root !== document.body && !viewMenu) return;
    // A known label that now fails the safety checks is a veto, not an
    // invitation to bypass it with another control or a new recording.
    if (routeSteps && items.some(({ kind, row, reason }) =>
      !kind && reason && routeSteps.some(([, , name]) => name === norm(row.label))
    )) return;
    // A duplicate destination would be ambiguous on replay, even if its
    // sibling has another role or would veto the recorded label.
    const vetoed = new Set();
    if (observing) {
      const names = new Set();
      for (const { kind, row, reason } of items) {
        const name = norm(row.label);
        if (!kind && reason) vetoed.add(name);
        if (kind && !["pane", "chooser"].includes(kind)) {
          if (names.has(name)) vetoed.add(name);
          names.add(name);
        }
      }
    }
    return items.filter(({ kind, row }) => kind && !vetoed.has(norm(row.label))).map(({ el, kind, row }) => ({
      el, step: [kind, row.role, norm(row.label)],
      region: kind === "pane" && controlled(el),
      trigger: viewMenu && norm(label(menuTriggers[0]) || menuTriggers[0].innerText),
      triggerElement: viewMenu && menuTriggers[0],
      menuId: viewMenu && root.id,
      open: row.on === true || (row.selected && row.on !== false &&
        (!controlled(el) || rendered(controlled(el)))),
    }));
  }
  items.sort((a, b) => a.rect.top - b.rect.top || a.rect.left - b.rect.left);
  // Reserve space for the named collection before a busy neighbouring
  // region fills the snapshot. Keep qualifiers for contextual matching.
  const candidatesForList = items.filter((x) => x.row.navigable !== undefined);
  // Preserve exact navigation for commands like “Show Watch list”.
  const exactShow = dialogue?.scope && !reply &&
    /^show (?!me |a |the list of )/.test(command) &&
    candidatesForList.slice(0, 80).some(({ row }) => norm(row.label) === target);
  if (members.size && candidatesForList.length > 80 && !exactShow)
    candidatesForList.sort((a, b) => members.has(b.el) - members.has(a.el));
  // Reconstruct entries below in visual order, including on spoken replies.
  const chosen = candidatesForList.slice(0, 80);
  for (const item of items)
    if (chosen.length < 100 && item.row.navigable === undefined)
      chosen.push(item);
  const entries = items.filter((x) => chosen.includes(x));
  for (const item of entries) {
    item.collection = groupSizes.get(item.group) > 1 && item.group.matches("section,fieldset,[role=group]");
  }
  // Keep visible row text local. A repeated button can stay in place while
  // the item beside it changes, even when there is no heading.
  const context = new Map();
  for (const { group, row } of entries)
    if (group && row.navigable !== undefined) context.set(group, []);
  const rowControls = new Map();
  for (const { group, row, title, el } of items) {
    if (!context.has(group)) continue;
    if (row.navigable === undefined) context.get(group).push(title);
    else {
      // A card title can itself be a link or button beside the action.
      if (!rowControls.has(group)) rowControls.set(group, []);
      rowControls.get(group).push([title, closest(el, "a")?.href]);
    }
  }
  // An action like Open depends on its row even when several actions
  // share a section. A named destination needn't track a separate status.
  for (const item of entries) {
    const words = context.get(item.group);
    if (words && item.row.navigable && rowAction(item.title))
      item.rowText = JSON.stringify([rowControls.get(item.group), words.filter((word) =>
        word !== item.heading && !/^\d+(?:\.\d+)?\s*(?:ms|s|sec|mins?)$/i.test(word))]);
  }
  for (const [group, words] of context) context.set(group, JSON.stringify(words));
  // Repeated actions with headings already have a timer-free row binding.
  const choiceText = (item) => item.heading && item.rowText !== undefined
    ? JSON.stringify([item.heading, item.rowText])
    : context.get(item.group);
  // Undefined means a unique label. Null means indistinguishable duplicates.
  function choiceContext(item) {
    const peers = entries.filter(
      (peer) => peer !== item && peer.row.navigable && peer.row.label === item.row.label,
    );
    if (!peers.length) return;
    const description = choiceText(item);
    if (!description || peers.some((peer) => choiceText(peer) === description))
      return null;
    return description;
  }
  function sameChoice(description, item) {
    if (description === undefined) return choiceContext(item) !== null;
    return description !== null && description === choiceText(item) &&
      choiceContext(item) !== null;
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
    id, contextual, command,
    signature,
    root,
    url: location.href,
    entries,
    nodes: entries.map((e) => e.el),
    focus,
    items,
    viewport: [innerWidth, innerHeight, devicePixelRatio, scrollX, scrollY],
  };
  const sameContext = (old) =>
    old &&
    old.url === location.href &&
    old.root === root &&
    old.focus === snapshot.focus;
  const same = (old, localChoice = false) =>
    sameContext(old) &&
    old.signature === signature &&
    snapshot.nodes.every((el, i) => old.nodes[i] === el &&
      (localChoice || old.entries[i].caption === entries[i].caption));

  function unchanged(old) {
    return same(old) && old.items.length === items.length &&
      old.viewport.every((n, i) => n === snapshot.viewport[i]) &&
      items.every(({ el, identity, rect, caption }, i) => {
        const before = old.items[i];
        return el === before.el && identity === before.identity && caption === before.caption &&
          ["x", "y", "width", "height"].every((k) => rect[k] === before.rect[k]);
      });
  }
  function rememberSnapshot() {
    state.snapshot = snapshot;
    setTimeout(() => {
      if (state.snapshot === snapshot) delete state.snapshot;
    }, 20000);
  }
  const directions = [
    ["left", "right"], ["top", "bottom"], ["up", "down"],
    ["next", "previous"], ["back", "forward"],
  ];
  if (resuming || (prior?.followup && modelReply)) {
    if (!unchanged(prior)) return interrupted("Page changed. Repeat the request.");
    if (resuming) {
      if (!displayed || danger.test(reply[2]) || sensitive.test(reply[2]))
        return interrupted("Destination unavailable. Repeat the request.");
      delete state.dialogue;
      // Keep only explicit directions from the spoken clarification.
      const words = norm(reply[2]).split(" ");
      snapshot.followup = directions.flat().filter((word) => words.includes(word));
      rememberSnapshot();
      return { rows };
    }
  }
  if (visual === "inspect") {
    const old = state.snapshot;
    const teaching = state.learning;
    if (visualViewport.scale !== 1) return;
    if (teaching) {
      if (!teaching.current(id)) return;
      // Keep DOM identities in the document. Compare both privacy scans
      // against the same turn, even across a redraw with identical labels.
      if (teaching.before?.id === id) {
        if (!unchanged(teaching.before)) return;
      } else teaching.before = snapshot;
    } else if (old?.id !== id || !unchanged(old)) return;
    const masks = [];
    const mask = (el) => {
      // Accessibility exclusions can still paint pixels, even when inert.
      if (!el) return;
      const { x, y, width, height } = el.getBoundingClientRect();
      if (width && height && x < innerWidth && y < innerHeight && x + width > 0 && y + height > 0)
        masks.push([x, y, width, height]);
    };
    // Only the active overlay is relevant when it obscures a larger page.
    if (root !== document.body) {
      const { left, top, right, bottom } = root.getBoundingClientRect();
      masks.push([0, 0, left, innerHeight], [right, 0, innerWidth - right, innerHeight],
        [0, 0, innerWidth, top], [0, bottom, innerWidth, innerHeight - bottom]);
    }
    if (teaching) mask(teaching.host);
    for (const el of tainted) mask(el);
    for (const tree of roots) {
      for (const el of all(tree, excluded + ",iframe,object,embed,video")) mask(el);
      const walker = document.createTreeWalker(tree, NodeFilter.SHOW_TEXT);
      for (let node; (node = walker.nextNode());) {
        if (!node.data.trim()) continue;
        const secret = sensitive.test(node.data);
        if (!secret && !closest(parent(node), "[aria-hidden=true],[inert]")) continue;
        const range = document.createRange();
        range.selectNodeContents(node);
        mask(range);
        if (secret) mask(node.parentElement || tree.host);
      }
    }
    return { width: innerWidth, height: innerHeight, masks };
  }

  function sameHeading(before, item) {
    if (before.heading === item.heading) return true;
    // A number may identify the item. Only tolerate a new count when
    // showing the updated heading, never when acting on a displayed choice.
    if (!modelReply) return false;
    const count = /^(.+) \d+$/;
    return before.collection && item.collection && count.test(before.heading) &&
      before.heading.match(count)[1] === item.heading.match(count)?.[1];
  }
  function sameControl(before, item, localChoice = false) {
    return before?.row.navigable && item?.row.navigable &&
      before.el === item.el && before.region === item.region &&
      before.group === item.group && before.rowText === item.rowText &&
      (localChoice ? before.choiceIdentity === item.choiceIdentity && sameHeading(before, item) :
        before.identity === item.identity && before.caption === item.caption);
  }
  // Screen coordinates and generated group numbers aren't part of identity.
  function liveKey(old, key, byNumber) {
    if (!sameContext(old)) return;
    const original = old.entries[key - 1];
    if (!original?.row.navigable) return;
    const { el, region, row } = original;
    const index = entries.findIndex((item) => sameControl(original, item, byNumber));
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
          item.el === after[i].el && item.identity === after[i].identity &&
          item.caption === after[i].caption,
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
      (!documentTarget(el) && /^toggle( |$)/.test(norm(row.label))) ||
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
      const candidates = [...new Set([request, subject, phrase].map(norm))].filter(Boolean);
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
    if (matches.every((list) => !list.length)) {
      // A card heading can name its only action. Require the same unique
      // destination in both scans, including controls beyond the model cap.
      if (opening && !disclosure && original.rowText !== undefined &&
          original.heading && norm(original.heading) === target) {
        const underHeading = (list) => list.filter((item) => item.row.navigable &&
            (norm(item.heading || "") === target || norm(item.title) === target));
        const scans = [underHeading(old.items), underHeading(items)];
        if (scans.every((list) => list.length === 1 && list[0].el === el)) return current;
        // Multiple actions on one card still qualify for RC6's region check.
        if (scans.some((list) => list.some((item) => item.group !== original.group))) return;
      }
      return unchangedRegion() ? current : undefined;
    }
    if (matches.every((list) => list.length === 1 && list[0].el === el))
      return current;
  }

  const keys = Object.keys(rows).filter((k) => rows[k].navigable);
  // The guide and direct questions share the same bounded, local action list.
  const isPane = (row) =>
    panel.test(panelName(row.label)) ||
    row.role === "tab" ||
    row.expanded !== undefined;
  const element = (tag, parent, value = "") => {
    const node = document.createElement(tag);
    node.textContent = value;
    parent?.append(node);
    return node;
  };
  // Keep the grouping local. Never change snapshot order or choice numbering.
  const list = (topic) => {
    const regions = new Map();
    const areas = landmarks + "," + paneLandmarks + ",[role=main]";
    const titles = all(root, headings).filter(
      (h) => text.has(h) && !privateNode(h) && !h.closest(controls),
    );
    for (const k of keys) {
      const row = rows[k];
      if (topic === "panes" && !isPane(row)) continue;
      const name = norm(row.label);
      if (!name || danger.test(name)) continue;
      const { el, rect, group } = entries[k - 1];
      const landmark = closest(el, areas);
      // Keep a card together when its buttons straddle a screen third.
      const area = [landmark, group]
        .map((node) => node?.getBoundingClientRect())
        .find((r) => r?.width && r.width < innerWidth * 0.75) || rect;
      const x = (Math.max(0, area.left) + Math.min(innerWidth, area.right)) / 2;
      const side = innerWidth < 640 ? "" : x < innerWidth / 3 ? "Left" :
        x > innerWidth * 2 / 3 ? "Right" : "Centre";
      const caption = safe(label(landmark), 60) ||
        safe(landmark?.getAttribute("role") || "", 20) || landmark?.localName || "Page";
      // A heading may introduce several sibling controls without a section.
      let context = row.group?.replace(/^\d+\s*/, "");
      if (!context) {
        const heading = titles.findLast((h) =>
          (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) &&
          h.closest(areas) === landmark &&
          (h.closest(groups) || root).contains(el));
        if (heading) context = safe(text.get(heading), 80);
      }
      const title = [side, caption, context && norm(context) !== norm(caption) && context]
        .filter(Boolean).join(" · ");
      if (!regions.has(title)) regions.set(title, { side, title, lines: [] });
      const matches = keys.filter((other) => norm(rows[other].label) === name);
      const status = [
        row.on === undefined ? "" : row.on ? "open" : "closed",
        row.selected && "selected",
        row.current && "current",
        matches.length > 1 && (matches.indexOf(k) + 1) + " of " + matches.length,
      ].filter(Boolean).join(" · ");
      regions.get(title).lines.push({ name, status, key: k });
    }
    const order = ["Left", "Centre", "Right"];
    return [...regions.values()].sort((a, b) => order.indexOf(a.side) - order.indexOf(b.side));
  };
  // Keep DOM bindings inside this document. Coordinates and generated
  // group numbers may change as other controls arrive or disappear.
  function binding(key, title) {
    const item = entries[key - 1];
    const { el, identity, group, region } = item;
    // Nearby text distinguishes repeated controls, but a changing status
    // beside a unique control does not change its destination.
    const description = choiceContext(item) === undefined ? undefined : context.get(group);
    return { el, group, region, root, destination: controlled(el),
      signature: JSON.stringify([location.href, identity, title, description]) };
  }
  function matchesBinding(a, b) {
    return Object.keys(a).every((key) => a[key] === b[key]);
  }
  const directory = (topic, sections, choose) => {
    const content = element("div");
    element("div", content, "“Iris show " + topic + "” opens this Help topic directly. Say Back for the index or Close help to leave.");
    if (!sections.length) {
      element("div", content, "No eligible " + topic + " in this view.");
      return content;
    }
    element("div", content, "Click an entry or say “Click five” or “Open Files”. Use the full label or the number shown.");
    const columns = element("div", content);
    columns.style.cssText = "columns:3 310px;column-gap:16px;margin-top:14px";
    for (const { title, lines } of sections) {
      const card = element("div", columns);
      card.style.cssText = "break-inside:avoid;background:#322951;border-radius:10px;padding:12px 16px;margin-bottom:12px";
      const heading = element("div", card, title);
      heading.style.cssText = "color:#8cebdd;font-weight:650;margin-bottom:6px";
      for (const item of lines) {
        const { name, status } = item;
        const line = element("button", card);
        line.style.cssText = "display:flex;justify-content:space-between;gap:10px;border-top:1px solid #ffffff18;break-inside:avoid;width:100%;text-align:left;padding:6px;margin-top:3px";
        line.onmousedown = (event) => event.preventDefault();
        line.onclick = () => choose(item);
        element("span", line, item.number + ". " + name);
        if (status) element("span", line, status).style.cssText =
          "color:#d4c8ff;font-size:0.9em;text-align:right";
      }
    }
    return content;
  };
  if (command === "guide refresh") {
    const sections = list(id);
    for (const section of sections)
      for (const item of section.lines) item.binding = binding(item.key, section.title);
    return sections;
  }
  let helpTopic;
  if (/^(panes|panels)$/.test(dialogue?.scope))
    helpTopic = "panes";
  else if (
    !dialogue &&
    /^(which|what|list|show|tell me)\b/.test(command) &&
    /\b(controls|buttons|links|panes|panels)\b/.test(command) &&
    !/^(show links|show hints)$/.test(command)
  )
    helpTopic = /\b(panes|panels)\b/.test(command) ? "panes" : "controls";
  if (id !== "hint" && (command === "help" || helpTopic)) {
    // Each row pairs a speakable example with its effect. The overview is
    // deliberately independent of the longer explanations on topic pages.
    const overview = [
      ["Getting around", ["Navigation", "Panes"], [
        ["Open a new tab", "Blank browser tab"],
        ["Open a new tab to example dot org", "Visit a site"],
        ["Next tab", "Switch right"],
        ["Previous tab", "Switch left"],
        ["Scroll down", "Move down the page"],
        ["Scroll up", "Move up the page"],
        ["Scroll to start", "Jump to the top"],
        ["Scroll to end", "Jump to the bottom"],
        ["Go back", "Previous page"],
        ["Go forward", "Next page in history"],
        ["Open second project", "Choose by position"],
        ["Switch project to Atlas", "Name before a comma"],
      ]],
      ["Writing & sending", ["Dictation"], [
        ["See you tomorrow", "Dictate in a field"],
        ["Dictate next tab", "Insert “next tab” literally"],
        ["Wait", "Pause automatic Enter"],
        ["Cancel", "Remove recent dictation"],
        ["Cancel all", "Ask to clear the field"],
        ["Send it", "Enter in a nonempty field"],
        ["Press Enter", "Unchanged draft only"],
        ["Iris dictate here", "Pin this field"],
        ["Iris clear dictation target", "Forget defaults"],
      ], "Auto-send can press Enter after two seconds."],
      ["Focus & controls", ["Controls"], [
        ["Iris show controls", "Open Help at Controls"],
        ["Iris show panes", "Open Help at Panes"],
        ["Iris close popup", "Dismiss one popup"],
        ["Click Settings", "Use a visible label"],
        ["Open Notifications", "Open a view"],
        ["Expand Details", "Reveal a section"],
        ["Focus Search", "Pick a field by label"],
        ["Tab", "Focus the next control"],
        ["Shift Tab", "Focus the previous control"],
        ["Toggle side panel", "Reverse its state"],
        ["Turn on dark mode", "Enable a preference"],
        ["Turn off dark mode", "Disable a preference"],
      ]],
      ["Keys & shortcuts", ["Keyboard"], [
        ["Arrow left", "Also right, up and down"],
        ["Page down", "Move one page down"],
        ["Page up", "Move one page up"],
        ["Press Home", "Jump to the start"],
        ["Press End", "Jump to the end"],
        ["Space", "Insert a space"],
        ["Backspace", "Erase before the caret"],
        ["Press Delete", "Erase after the caret"],
        ["Enter", "Press Enter directly"],
        ["Escape", "Press Escape"],
        ["Press F2", "Keys A–Z, 0–9 and F1–F12"],
        ["Control Shift P", "Add Ctrl, Alt or Shift to a key"],
      ]],
      ["Hints & choices", ["Hints"], [
        ["Iris show links", "Hint codes for 15 seconds"],
        ["Iris list buttons", "Choices by type"],
        ["Iris list projects", "Choices by region"],
        ["In dialogs only", ""],
        ["Delta Foxtrot", "Choose DF. Click is optional."],
        ["Second", "Choose match 2"],
        ["Two", "List items 1–10"],
        ["Travel", "Match words in a list"],
        ["Yes", "Confirm within 10 seconds"],
        ["No", "Decline"],
        ["Cancel", "Dismiss hints or choices"],
      ]],
      ["Voice & help", ["Listening", "Aliases"], [
        ["Iris", "Wake from standby"],
        ["Iris off", "Enter standby"],
        ["Mic check", "Test recognition"],
        ["Help", "Open this guide"],
        ["In dialogs only", ""],
        ["Aliases", "See other ways to say it"],
        ["Scroll down", "Read Help or a response"],
        ["Scroll up", "Read earlier lines"],
        ["Back", "Return or dismiss"],
        ["Close help", "Leave this guide"],
        ["Close", "Dismiss a response"],
        ["Stop", "Leave a numbered list"],
      ]],
    ];
    const topics = {
      Panes: null,
      Controls: null,
      Aliases: [
        ["Navigation", [
          ["Open Settings", "Iris view Settings"],
          ["Iris show panes", "Iris show panels"],
          ["Iris show controls", "Iris show buttons"],
          ["Iris show links", "Also recognises “Iris showlinks”."],
        ]],
        ["Keys & listening", [
          ["Press F2", "Hit F2"],
          ["Escape", "Esc"],
          ["Iris", "Iris on"],
          ["Iris off", "Iris stop"],
        ]],
        ["Dialog replies", [
          ["Stop", "Cancel a numbered list with “Back”."],
          ["Close", "Dismiss a response with “Escape”."],
          ["Panes", "Say “Panels” in Help."],
        ]],
      ],
      Navigation: [
        ["Browser tabs & history", [
          ["Open a new tab", "Open a blank tab in this window."],
          ["Open a new tab to example dot org", "One HTTPS domain, without a path."],
          ["Next tab", "Move one browser tab to the right."],
          ["Previous tab", "Move one browser tab to the left."],
          ["Go back", "Visit the previous page in this tab."],
          ["Go forward", "Move ahead in this tab’s history."],
        ]],
        ["Scrolling", [
          ["Scroll to start", "Jump to the top of the page or pane."],
          ["Scroll to end", "Jump to the bottom of the page or pane."],
          ["Scroll up", "Read earlier content."],
          ["Scroll down", "Read further down the page."],
        ]],
        ["Visible destinations", [
          ["Open Notifications", "Use the label of a visible destination."],
          ["Click Settings", "If asked, say the number shown."],
          ["Iris choose atlas dot md", "Open atlas.md. Say “dot” before the extension."],
          ["Click the file below atlas.md", "Keep both files visible in the same column. You can also say above."],
          ["Switch project to Atlas", "Match the name before a comma."],
          ["Open second project", "Use first through fifth in a uniform Projects region."],
        ]],
        ["Learning a route", [
          ["Open Notifications", "When Iris asks, describe the next control or click it. Combine speech and clicks in any order."],
          ["Cancel", "Stop teaching without saving."],
          ["Yes", "Check the preview before saving. Say No to discard it."],
        ]],
        ["Correcting a command", [
          ["Iris, that was wrong", "Correct the last navigation interpretation within 30 seconds. Iris removes mistaken wording without undoing the action."],
          ["Show or describe the view", "Speak without the wake word or click straight away. Review the replacement and say Yes to save it on this site."],
          ["Cancel", "Stop without saving a replacement. Iris may learn the wording again on a future request."],
        ]],
        ["After an interruption", [
          ["Open Notifications", "Check the page or toolbar message. Return to the intended view and repeat your original request once the page settles."],
        ]],
        ["Panes & settings", [
          ["Iris close popup", "Dismiss the active popup. Repeat for another layer."],
          ["Expand Details", "Reveal a named view."],
          ["Toggle side panel", "Change a panel’s current state."],
          ["Turn on dark mode", "Enable a visible preference."],
          ["Turn off dark mode", "Disable it."],
          ["Iris show panes", "Inspect available views before acting."],
        ]],
      ],
      Dictation: [
        ["Starting", [
          ["Focus Search", "Use a unique field label."],
          ["Iris dictate here", "Pin the focused field for this site."],
          ["Iris clear dictation target", "Forget pinned and learned targets."],
          ["Dictate next tab", "Insert “next tab” literally."],
        ]],
        ["Command drafts", [
          ["Slash plan", "Start an empty editor with /plan without sending."],
          ["Dollar tide table", "Insert $tide-table in an empty editor without sending."],
        ]],
        ["Pausing", [
          ["Wait", "Say Wait, Hold on or Cancel send to keep the draft. During the countdown, “Iris wait” works too."],
          ["Escape", "Press the key to interrupt the countdown."],
          ["Um", "A filler or empty transcript restarts the timer only for an unchanged pending draft."],
        ]],
        ["Correcting", [
          ["Cancel", "Remove unchanged recent dictation."],
          ["Cancel all", "Request clearing everything, including typed text."],
          ["Yes", "Approve clearing within 10 seconds."],
          ["No", "Keep the text."],
        ]],
        ["Sending", [
          ["Send it", "Press Enter once in the focused nonempty editor, including typed or pasted text."],
          ["Press Enter", "Requires an unchanged tracked draft."],
          ["Enter", "Direct keypress. Check what the page did before repeating."],
        ]],
      ],
      Keyboard: [
        ["Movement", [
          ["Tab", "Move focus forward."],
          ["Shift Tab", "Move focus back."],
          ["Arrow left", "Use left, right, up or down."],
          ["Page up", "Move one page up."],
          ["Page down", "Move one page down."],
          ["Press Home", "Jump to the start."],
          ["Press End", "Jump to the end."],
        ]],
        ["Editing", [
          ["Space", "Insert a space."],
          ["Backspace", "Erase before the caret."],
          ["Press Delete", "Erase after the caret."],
          ["Escape", "Send Escape."],
          ["Enter", "Direct key. Press Enter requires an unchanged draft."],
        ]],
        ["Combinations", [
          ["Press F2", "Use Press for single letters, digits, F1–F12, Home, End and Delete."],
          ["Control C", "Add Control, Alt or Shift before a key."],
          ["Control Shift P", "Combine modifiers before a key."],
          ["Control W", "Closing shortcuts can ask for Yes or No. Keep the intended Linux window focused."],
        ]],
      ],
      Hints: [
        ["Point by code", [
          ["Iris show links", "Show Iris codes on controls and fields for 15 seconds."],
          ["Delta Foxtrot", "While hints are visible, choose DF with or without Click. Fields only receive focus."],
          ["Cancel", "Dismiss the hints."],
        ]],
        ["Ask for choices", [
          ["Iris list buttons", "Ask for visible destinations by role or region."],
          ["Iris list projects", "Prioritize the Projects region and list up to ten visible choices in screen order."],
          ["Two", "Choose 1–10 within 20 seconds. If the destination changes, ask for a fresh list."],
          ["Travel", "Use consecutive words from a label or heading."],
          ["Stop", "Leave the list."],
        ]],
        ["Other replies", [
          ["Second", "For duplicate controls or files, say “second” or “number two” for the second match shown."],
          ["Scroll down", "Read more of a response."],
          ["Scroll up", "Return to earlier lines."],
          ["Close", "Dismiss a response."],
          ["Yes", "Confirm a shortcut or clearing text."],
          ["No", "Decline the request."],
        ]],
      ],
      Listening: [
        ["Microphone", [
          ["Mic check", "Test recognition."],
          ["Iris off", "Enter standby."],
          ["Iris", "Wake. You can also say “Iris on”. Click the toolbar icon while awake to release the microphone."],
        ]],
        ["Inside Help", [
          ["Keyboard", "Say or click a topic. In Panes and Controls, click a live entry or say “Click” and its number."],
          ["Back", "Return to the overview. Back there closes Help."],
          ["Close help", "Leave the guide."],
        ]],
      ],
    };
    const host = element("div");
    host.popover = "manual";
    host.style.cssText =
      "all:initial;position:fixed;inset:0;margin:auto;width:min(1460px,96vw);height:fit-content;max-height:96dvh;overflow:hidden;border-radius:18px;background:#201a37;color:white;box-shadow:0 12px 64px #09051c80";
    const shadow = host.attachShadow({ mode: "closed" });
    element("style", shadow, `
      section{display:flex;flex-direction:column;max-height:96dvh;font:15px/1.35 system-ui;color-scheme:dark;overflow-wrap:anywhere}
      nav,header,h2{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
      nav{justify-content:space-between;padding:12px 18px;background:#2b2248}
      header{font-size:19px;font-weight:650;margin-right:auto}
      button{background:#50417d;color:white;border:1px solid #7965ad;border-radius:7px;padding:5px 12px;font:600 14px system-ui;cursor:pointer}
      button:hover,button:focus-visible{background:#6953a9}
      article{overflow:auto;overscroll-behavior:contain;padding:12px 16px 16px}
      main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,350px),1fr));gap:12px}
      aside{background:#30274d;border-radius:12px;padding:12px 15px}
      h2{font-size:17px;margin:0 0 7px;color:#8cebdd}
      h2 span{margin-right:auto}
      p{display:flex;justify-content:space-between;gap:12px;margin:0;padding:3px 0;border-top:1px solid #ffffff13}
      b{font-weight:560} p span{color:#d2caea;text-align:right;font-size:.94em}
      strong{display:block;color:#8cebdd;font-size:13px;margin:7px 0 3px}
      footer,small{display:block;color:#d2caea;font-size:14px;margin-top:10px}
      .detail:has(aside:nth-child(4):last-child){grid-template-columns:repeat(auto-fit,minmax(min(100%,max(350px,40%)),1fr))}
      .detail p{display:grid;gap:3px;padding:10px 0}
      .detail p span{text-align:left}
      @media(min-width:1150px){
        main:not(.detail){grid-template-columns:repeat(3,minmax(0,1fr))}
        section{font-size:clamp(14px,1.7dvh,15px);line-height:1.25}
        p{padding:clamp(.75px,1dvh - 6.5px,4px) 0}
        aside{padding:clamp(7px,3dvh - 14px,14px) 14px}
        nav{padding:8px 16px}article{padding:8px 12px}footer,small{margin-top:5px}h2{margin-bottom:4px}main{gap:9px}
      }
      @media(max-width:540px){
        header{width:100%;font-size:16px}nav{justify-content:flex-start}
        article,nav,aside{padding:10px}p{display:grid;gap:2px;padding:6px 0}p span{text-align:left}
      }
    `);
    const original = document.activeElement;
    const box = element("section", shadow);
    const nav = element("nav", box);
    const head = element("header", nav);
    const body = element("article", box);
    function cards(groups, detail) {
      const grid = element("main", body);
      if (detail) grid.className = "detail";
      for (const [title, names, lines, note] of groups) {
        const card = element("aside", grid);
        const heading = element("h2", card);
        element("span", heading, title);
        for (const name of names) button(heading, name);
        for (const [phrase, effect] of lines) {
          if (!effect) {
            element("strong", card, phrase);
            continue;
          }
          const row = element("p", card);
          element("b", row, phrase);
          element("span", row, effect);
        }
        if (note) element("small", card, note);
      }
    }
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
    let select;
    const numbers = new Map();
    let nextNumber = 1;
    function spokenNumber(n) {
      const small = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
      const tens = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
      if (n < 20) return small[n];
      if (n >= 100 && n < 1000)
        return small[Math.floor(n / 100)] + " hundred" + (n % 100 ? " " + spokenNumber(n % 100) : "");
      if (n < 100) return tens[Math.floor(n / 10)] + (n % 10 ? " " + small[n % 10] : "");
    }
    function render(phrase, alias) {
      let word = alias || phrase;
      if (["close help", "escape", "cancel"].includes(word)) return close();
      if (isScroll(word)) return scrollArea(body, word, 0.8);
      if (word === "show controls" || word === "show panes") word = word.slice(5);
      if (word === "pains" || word === "panels") word = "panes";
      const topic = Object.keys(topics).find(
        (name) => name.toLowerCase() === word,
      );
      if (word === "back" && !inTopic) return close();
      if (!topic && word !== "back" && word !== "help") {
        // Topic aliases must not turn prose into a page label.
        if (select) return select(norm(phrase));
        head.textContent = "Iris · Say a topic, Back or Close help";
        return;
      }
      select = null;
      inTopic = !!topic;
      clearInterval(timer);
      head.textContent = "Iris · " + (topic || "Say a topic · Close help to try commands");
      body.replaceChildren();
      if (!topic) {
        cards(overview, false);
        element("footer", body, "Haiku · “Iris respond with a short greeting” sends just the request. “Iris describe this page” includes visible page context.");
      } else if (topics[topic]) {
        if (topic === "Aliases") {
          const note = element("aside", body);
          note.style.marginBottom = "12px";
          element("h2", note, "When to say “Iris”");
          element("div", note, "Say the examples as shown. For long or sentence-like labels, start with “Iris” to distinguish a page command from dictation. Try “Iris click Plan and budget”.");
          element("div", note, "Start general questions with Iris. Page requests may share visible text with Haiku. If you enable screenshots in Diagnostics, assisted navigation and lists can also send the visible tab.");
          element("div", note, "Say Wait, Cancel and Send it on their own. During auto-send, you can also say “Iris hold on” or “Iris cancel send”.");
        }
        cards(topics[topic].map(([title, lines]) => [title, [], lines]), true);
      } else {
        let previous;
        let choices = [];
        const choose = (item, verb = "click", byLabel = false) => {
          if (!host.isConnected || !choices.includes(item)) return;
          const result = pageCommand(verb + " " + item.name, "guide select",
            { item, topic: word, byLabel, close });
          if (host.isConnected)
            head.textContent = result?.error || result?.text || "Target changed. Check the list and try its current number.";
        };
        select = (reply) => {
          const label = reply.replace(/^(click|open) /, "");
          const number = label.replace(/^number /, "");
          // A retired number must never fall through to a numeric label.
          const index = numbers.get(number);
          const numbered = choices.find((item) => item.number === index);
          const matches = choices.filter((item) => item.name === label || item.name === reply);
          if (index && !numbered) {
            head.textContent = "That number is no longer listed. Check the current numbers.";
            return;
          }
          if (!numbered && matches.length !== 1) {
            // Suggest similar labels, but never turn a partial match into a click.
            const near = choices.filter(({ name }) => label.length >= 3 &&
              (name.includes(label) || (name.length >= 3 && label.includes(name))));
            head.textContent = matches.length ? "Several matches. Say Click and the number."
              : near.length === 1 ? "Did you mean “" + near[0].name + "”? Say Click " + near[0].name + "."
              : near.length > 1 ? "Several similar labels. Say Click and the number."
              : "No exact match. Say Click and the full label or number, Back or Close help.";
            return;
          }
          choose(numbered || matches[0], reply.startsWith("open ") ? "open" : "click", !numbered);
        };
        const refresh = () => {
          if (!host.isConnected) return close();
          const sections = pageCommand("guide refresh", word);
          if (!Array.isArray(sections)) return;
          const current = sections.flatMap((section) => section.lines);
          for (const item of current) {
            const old = choices.find((x) => matchesBinding(x.binding, item.binding));
            item.number = old?.number ?? nextNumber++;
            if (!old) {
              numbers.set(String(item.number), item.number);
              numbers.set(spokenNumber(item.number), item.number);
            }
          }
          const signature = JSON.stringify(sections, (key, value) => key === "binding" ? undefined : value);
          if (signature === previous) return;
          previous = signature;
          choices = current;
          const scroll = body.scrollTop;
          body.replaceChildren(directory(word, sections, choose));
          body.scrollTop = scroll;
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
    render(helpTopic || "help");
    return { text: "Help", keepNotice: true };
  }
  let selectedKey;
  // Vimium's private hint map is unavailable in this isolated world. Bind
  // spoken pairs to Iris's own eligible DOM nodes, never type hint letters.
  const hintPrompt = "Say two phonetic letters (Click optional) or Cancel";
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
      "Iris hints · Vimium unavailable · " + hintPrompt;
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
      text: "Vimium hints unavailable. Iris hints active for 15 seconds. " + hintPrompt,
      keepNotice: true,
    };
  }
  if (id === "hint") {
    const hints = state.hints;
    if (hints && command !== "cancel" && !hints.map.has(command)) {
      hints.caption.textContent = "Try again. " + hintPrompt;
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
  if (exactShow) dialogue = null;
  // Only the worker can initiate a dialogue or deliver a selection. A model
  // response may narrow the candidates, but can never activate one here.
  if (dialogue) {
    const eligible = keys.filter((key) => {
      const row = rows[key];
      const el = entries[Number(key) - 1].el;
      const link = closest(el, "a");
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
      const { row } = entries[key - 1];
      return {
        key,
        description: choiceContext(entries[key - 1]),
        text: [row.group?.replace(/^\d+\s*/, ""), row.label]
          .filter(Boolean)
          .join(" · "),
      };
    };
    const currentKey = (option, original) =>
      original.url === location.href && original.root === root && eligible.find((key) => {
        const item = entries[key - 1];
        return sameControl(original.entries[option.key - 1], item, true) &&
          (same(original, !reply) || sameChoice(option.description, item));
      });
    const present = (options, heading, original = snapshot) => {
      if (!options.length)
        return notice("No matching visible destinations.", true);
      const shown = options.slice(0, 10);
      state.dialogue = { id, options: shown, original, scope };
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
      // Only strip a recognition alias for a numbered reply, never a label.
      const index = choiceIndex(dialogue.aliasPhrase?.replace(/^switch to /, "") || words);
      const topic = words.replace(
        /^(?:the )?one (?:about|with|called|for) /,
        "",
      );
      const matches =
        index >= 0 || /^(?:number |option )?\d+$/.test(words)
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
        const options = prior.options
          .filter((option) => proposed.includes(option.key))
          .map((option) => currentKey(option, prior))
          .filter(Boolean)
          .map(choice);
        return present(options, "Choose one.");
      }
      const scope = listScope;
      const local = eligible.filter(
        (k) =>
          /^(?:destinations|options|choices|controls)$/.test(scope) ||
          (scope === collection && members.has(entries[k - 1].el)) ||
          norm(rows[k].label) === scope ||
          rows[k].role + "s" === scope,
      );
      // A collection heading names the whole row, not a particular link
      // within it. Keep those rows in budget for contextual selection.
      const seenRows = new Set();
      const mixedRows = scope === collection && local.some((key) => {
        const { el, group } = entries[key - 1];
        if (!members.has(el) ||
            !group?.matches("li,tr,article,[role=listitem],[role=row],[role=article]"))
          return false;
        // A group enclosing the whole collection isn't one of its rows.
        if (contains(group, members.get(el)))
          return false;
        if (seenRows.has(group)) return true;
        seenRows.add(group);
        return false;
      });
      if (local.length && !mixedRows) return present(local.map(choice), "Choose one.");
      snapshot.options = eligible.map(choice);
      // Fall through to the bounded contextual lookup, never exact activation.
    }
  }
  const navigate = isNavigation(command);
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
        !contains(destination, el) &&
        destination.matches("aside,[role=tabpanel],[role=complementary]")) ||
        panel.test(effect) ||
        /^toggle /i.test(row.label)) &&
      !all(root, "[aria-controls]").some(
        (other) => other !== el && controlled(other) === destination,
      )
    );
  }
  // Make a validated local item beyond the model limit available to the
  // same activation checks as an ordinary numbered row.
  function localKey(item) {
    if (entries.includes(item)) return String(entries.indexOf(item) + 1);
    const key = String(entries.push(item));
    rows[key] = item.row;
    keys.push(key);
    return key;
  }
  // Strip change counts and status markers, not arbitrary trailing words.
  function fileParts(title) {
    return title.replace(/(?: [+-]\d+)+$/, "")
      .replace(/, (?:modified|added|deleted|renamed|untracked)$/i, "")
      .replace(/ [MADRU]$/, "").split(/[\\/]/).at(-1)
      .toLowerCase().match(/^(.+)\.([a-z0-9]*[a-z][a-z0-9]*)$/);
  }
  // Match the same extensions as fileParts. Spoken menu descriptions
  // and decimal versions still need ordinary page matching.
  const dotted = !target.endsWith(" dot menu") &&
    target.match(/^(.+)(?: dot |\.)([a-z0-9]*[a-z][a-z0-9]*|[a-z](?: [a-z])+)$/);
  // Join spoken words and internal separators, preserving punctuation
  // such as the first dot in “atlas.min.js” and leading underscores.
  const stem = (name) => name.toLowerCase().replace(/(?<=[\p{L}\p{N}])[ _-](?=[\p{L}\p{N}])/gu, "");
  const spatial = dotted && dotted[1].match(
    /^(?:on (?:the )?)?(?:file|row|item) (above|below) (.+)$/,
  );
  function adjacentFile(candidate) {
    const anchors = items.filter(({ row, title }) => {
      const parts = fileParts(title);
      return row.navigable !== undefined && parts &&
        parts[2] === dotted[2].replaceAll(" ", "") &&
        stem(parts[1]) === stem(spatial[2].replaceAll(" dot ", "."));
    });
    if (anchors.length !== 1) return false;
    const [anchor] = anchors;
    if (candidate.region !== anchor.region) return false;
    // A row operation can end in the same extension as its file.
    if (/^(?:copy|move|rename|duplicate|cut|paste|open|preview|view)\s/i.test(candidate.title))
      return false;
    // Shared borders and tight line spacing can overlap adjacent rows.
    // Limit the overlap by the smaller control to keep row actions together.
    const above = (a, b) => a.bottom <= b.top + 0.2 * Math.min(a.height, b.height);
    const [upper, lower] = spatial[1] === "below"
      ? [anchor.rect, candidate.rect] : [candidate.rect, anchor.rect];
    const inColumn = (rect) =>
      rect.left < anchor.rect.right && rect.right > anchor.rect.left;
    if (!inColumn(candidate.rect) || !above(upper, lower)) return false;
    // A sibling named after the file can be an operation with an unfamiliar verb.
    if (items.some((other) =>
      other !== candidate && other.region === anchor.region &&
      other.row.navigable !== undefined && fileParts(other.title) &&
      candidate.title.toLowerCase().endsWith(" " + other.title.toLowerCase()) &&
      !above(other.rect, candidate.rect) && !above(candidate.rect, other.rect)))
      return false;
    // A same-row action is not a file. Accept an extensionless peer only
    // when it is the sole matching control on its row.
    if (!fileParts(candidate.title)) {
      if (candidate.row.role !== anchor.row.role) return false;
      const competing = items.some((other) =>
        other !== candidate && other.region === anchor.region &&
        other.row.navigable !== undefined && inColumn(other.rect) &&
        !above(other.rect, candidate.rect) && !above(candidate.rect, other.rect) &&
        (other.row.role === anchor.row.role || fileParts(other.title)));
      if (competing) return false;
    }
    // Check local geometry before label and hit filtering. A covered or
    // private control still occupies a row between the two files.
    for (const el of candidates) {
      if (!el.matches(controls) || !visible(el)) continue;
      const rect = el.getBoundingClientRect();
      if (inColumn(rect) && above(upper, rect) && above(rect, lower)) return false;
    }
    return true;
  }
  const descriptive = target.includes(" about ") || target.startsWith("link to ") ||
    /^(?:thread|project|conversation|chat) (?:with|in|for) /.test(target);
  function dottedPrefix({ title, row }) {
    if (row.role === "treeitem" || fileParts(title)) return false;
    const name = target.replaceAll(" dot ", ".");
    const label = title.toLowerCase();
    return label.startsWith(name + " ") || label.startsWith(name + ",");
  }
  function namedFile() {
    if (!dotted) return;
    const controls = items.filter(({ row }) => row.navigable !== undefined);
    if (target.includes(" dot ") && controls.some(({ title }) => norm(title) === target))
      return; // A literal label such as “polka dot dress”.
    // Include both readings so “file notes.md” cannot silently choose
    // between file-notes.md and notes.md.
    const literal = dotted[1].replaceAll(" dot ", ".");
    const subject = command.startsWith("click on ")
      ? literal.replace(/^on (?:the )?/, "") : literal;
    const wanted = [literal, subject.replace(/^file (?:called |named )?/, "")].map(stem);
    const extension = dotted[2].replaceAll(" ", "");
    const files = controls.filter(({ title }) => fileParts(title));
    const exact = files.filter(({ title }) => {
      const [, name, suffix] = fileParts(title);
      return suffix === extension && wanted.includes(stem(name));
    });
    if (exact.length === 1) {
      const item = exact[0];
      if (!item.row.navigable) return unavailable(item.reason);
      if (revealed && !contains(pane.container, item.el)) return changed();
      return activate(localKey(item));
    }
    if (exact.length > 1 && exact.every((item) => item.row.navigable &&
        entries.includes(item) && (!revealed || contains(pane.container, item.el))))
      return askChoice(exact.map(localKey), "ambiguous");
    // A final full stop on a dotted abbreviation is lost in speech routing.
    // Preserve internal punctuation so a similar filename cannot qualify.
    if (!exact.length && controls.some(({ title }) =>
        title.toLowerCase().replace(/\.$/, "") === target)) {
      target = norm(target);
      return;
    }
    // Dotted project names and descriptions can need contextual matching.
    // Keep a plain filename miss local when only similar names are present.
    if (!exact.length && (descriptive || controls.some(dottedPrefix)))
      return;
    const names = (exact.length ? exact : files).filter(({ row }) => row.navigable)
      .slice(0, 4).map(({ row }) => row.label);
    return question("Please name one visible file." + (names.length ? " " + names.join(", ") : ""),
      exact.length > 1 ? "ambiguous" : "destination-hidden");
  }
  function controlState(el, row) {
    return el.matches("details > summary") ? el.parentElement.open : row.on;
  }
  function activate(key) {
    if (!keys.includes(key) || (!navigate && !ordinal))
      return notice(
        "I can’t verify safe navigation. Review and confirm the action manually on the page.",
        true,
      );
    const { el, tabTitle, title } = entries[key - 1];
    if (danger.test(selectedChoice?.command || command) &&
        !(tabTitle && norm(title) === target))
      return unavailable("action");
    if (!el.isConnected || !hit(el, el.getBoundingClientRect())) return;
    const link = closest(el, "a");
    if (
      link &&
      new URL(link.href).origin !== location.origin &&
      ((id === "guide select" && !reply.byLabel) ||
        norm(command.replace(/^(open|click|go to|view) /, "")) !== norm(rows[key].label))
    )
      return notice(
        id === "guide select" && !reply.byLabel
          ? "External links need a unique label. Say Open and its label, or close Help and click the link on the page."
          : "For an external link, say “open” followed by its exact label.",
        true,
      );
    const row = rows[key];
    const destination = controlled(el);
    const { paneControl } = entries[key - 1];
    // Matching strips action verbs. Recheck the action on the chosen
    // control, including ordinary links and model or ordinal choices.
    if (unsupportedClose)
      return notice("To close a pane, say turn off followed by its exact name.", true);
    // Recheck the action on the live control, including numbered choices.
    const action = documentTarget(el) ? "" : norm(row.label);
    const on = controlState(el, row);
    // An unpressed “Hide” button does not mean the pane is collapsed.
    // Only a disclosure reports the pane's state independently of its label.
    if (closesPane(action)) {
      const disclosure = el.matches('details > summary,[aria-expanded="true"],[aria-expanded="false"]');
      if (wantsOpen && !(disclosure && on === false))
        return { text: "That pane is already open" };
      if (!disclosure && /^turn (on|off) /.test(request))
        return notice("Current state unknown. Check the control first.", true);
    }
    const toggleLabel = /^toggle( |$)/.test(action);
    if (stateRequest && (!paneControl ||
        (on === undefined && !toggleLabel &&
          !(request.startsWith("turn on ") && /^(show|open|expand) /.test(action)))))
      return notice("Name a matching toggle or change the control manually.", true);
    if (
      wantsOpen &&
      (paneControl || toggleLabel) &&
      !entries[key - 1].preference &&
      (row.on === true ||
        ((row.selected || row.current) &&
          row.on !== false &&
          (!destination || rendered(destination))) ||
        (el.matches("summary") && el.parentElement?.open) ||
        controlsOpenPane(el, row, destination))
    )
      return { text: row.label + " is already open" };
    if (
      wantsOpen &&
      toggleLabel &&
      row.on === undefined &&
      (!destination || destination.checkVisibility())
    )
      return blocked(
        "unknown-state",
        "I can’t tell whether this pane is open. Check it before saying toggle.",
      );
    // A number selects the control, while the original request determines
    // whether to open it, reverse its state or leave it alone.
    const stateful =
      el.matches("[aria-pressed],[role=switch],[aria-checked]") ||
      (paneControl && (stateRequest || panel.test(panelName(row.label))) && on !== undefined);
    if (
      stateful &&
      (!isNavigation(request) ||
        (!entries[key - 1].visibility && !toggleLabel && !panelMatch(row.label)) ||
        (!wantsOpen && !/^(toggle|turn on|turn off|click) /.test(request)))
    )
      return notice("Name the exact panel or preference to toggle.", true);
    // “Show” can be a one-way action. Only a toggle needs a known state
    // to satisfy a request for a specific state.
    if (
      (stateful && !/^(toggle|click) /.test(request)) ||
      (toggleLabel && /^turn (on|off) /.test(request))
    ) {
      if (on === undefined)
        return notice("Current state unknown. Check the control first.", true);
      if (on === !request.startsWith("turn off "))
        return { text: row.label + " is already " + (on ? "on" : "off") };
    }
    if (id === "guide select") reply.close();
    el.click();
    return {
      outcome: "acted",
      text: (on === undefined ? "Opened " : "Toggled ") + row.label,
    };
  }
  function askChoice(matches, category) {
    const keys = matches.slice(0, 10);
    state.choice = {
      ...snapshot,
      descriptions: Object.fromEntries(
        keys.map((key) => [key, choiceContext(entries[key - 1])]),
      ),
      keys,
      command,
      opening,
      target,
    };
    // Compare the same visible group text used for revalidation. Shared
    // metadata can come before the status that distinguishes two rows.
    const choices = keys.map((key) => {
      const { group, row, title } = entries[key - 1];
      const heading = row.group?.replace(/^\d+\s*/, "");
      const nearby = JSON.parse(context.get(group) || "[]")
        .filter((word) => word !== heading && word !== title);
      return { row, title, heading, nearby };
    });
    const lines = choices.map(({ row, title, heading, nearby }, i) => {
      const distinct = nearby.filter((word) =>
        choices.some((other) => other.title === title && !other.nearby.includes(word)),
      );
      const details = [
        heading,
        title,
        row.current && "current",
        row.selected && "selected",
        row.expanded !== undefined
          ? (row.expanded ? "expanded" : "collapsed")
          : row.on !== undefined && (row.on ? "on" : "off"),
        ...(distinct.length ? distinct : nearby.slice(0, 2)).map((word) => safe(word, 150)),
        row.region,
      ];
      return (i + 1) + ". " + [...new Set(details.filter(Boolean))].join(" · ");
    });
    const message = [
      matches.length > 10 ? "Which one? (first 10)" : "Which one?",
      ...lines,
      "Say a number or Back.",
    ].join("\n");
    return { ...question(message, category), numbered: true };
  }
  if (id === "guide select") {
    const { item, topic, byLabel } = reply;
    const matches = list(topic).flatMap(({ title, lines }) =>
      lines.filter((line) => line.name === item.name)
        .map(({ key }) => ({ key, binding: binding(key, title) })));
    if (byLabel && matches.length !== 1) return;
    const live = matches.find((line) => matchesBinding(item.binding, line.binding));
    if (live) return activate(live.key);
    return;
  }
  if (selectedKey) return activate(selectedKey);
  if (!reply) {
    delete state.choice;
    if (ordinal) {
      if (!selectedChoice)
        return notice("Please name the control again.", true);
      let key = selectedChoice.keys[choiceNumber];
      if (!same(selectedChoice, true) ||
          !sameControl(selectedChoice.entries[key - 1], entries[key - 1], true))
        key = liveKey(selectedChoice, key, true);
      if (!key) return notice("Please name the control again.", true);
      return activate(key);
    }
    // “File below example.md” must not select below-example.md locally.
    if (localNavigation(command) && !dialogue && !spatial) {
      const file = namedFile();
      if (file) return file;
      const matches = Object.keys(rows).filter((k) => {
        const row = rows[k];
        const el = entries[k - 1].el;
        if (
          row.navigable === undefined ||
          (revealed && !contains(pane.container, el))
        )
          return false;
        return (
          norm(row.label) === target ||
          (panel.test(panelName(row.label)) && panelMatch(row.label)) ||
          (stateRequest && row.on !== undefined && panelMatch(row.label)) ||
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
      if (exact.length > 1) return askChoice(exact, "ambiguous");
      if (revealed) {
        // Let this same request bind the verified opener to its first step.
        state.reveal = pane;
        return blocked(
          "pane-missing",
          "The pane opened without a matching control. Check its labels and try again.",
        );
      }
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
            !closest(el, "a,[aria-checked],[role=switch]") &&
            container &&
            contains(root, container) &&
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
          return { outcome: "acted", reveal: true };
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
    const teachable = opening && !danger.test(command) && root === document.body &&
      !/^(first|second|third|fourth|fifth|next|previous) /.test(target) &&
      !items.some(({ row }) => row.navigable !== undefined && norm(row.label) === target);
    // An unknown request may refer to a visible destination. Decide locally
    // before allowing any rows or pixels to leave this document.
    if (wording === "context" && !dialogue && !revealed) {
      const words = " " + norm(command).replace(/^(?:(?:can|could|would|will) you (?:please )?)?\S+ /, "") + " ";
      const named = entries.some(({ row }) => {
        const name = norm(row.label.split(",")[0]);
        return row.navigable !== undefined && name.length > 2 && words.endsWith(" " + name + " ");
      });
      const pageReference = /\b(?:visible|selected|highlighted|on screen|(?:the|this|my|current) (?:\w+ ){0,3}(?:threads?|panes?|panels?|links?|buttons?|sidebar|menus?|dialogs?))\b/.test(command);
      if (!named && !pageReference)
        return { outcome: "context-free" };
    }
    // Only the initial untouched scan may offer a command, including when
    // the request has no locally recognized navigation verb.
    const miss = (navigate || wording) && !dialogue && !revealed;
    if (!entries.length && (!miss || danger.test(command)))
      return { ...notice("No visible controls or readable text.", true), teachable };
    rememberSnapshot();
    if (new TextEncoder().encode(JSON.stringify(rows)).length > 63000)
      return { ...notice("Too many controls. Narrow the view and try again.", true), teachable };
    const app = document
      .querySelector('meta[name="application-name"]')
      ?.content.trim();
    const application =
      app && /^[a-z][a-z -]{0,30}$/i.test(app) && !sensitive.test(app)
        ? app
        : undefined;
    return {
      rows, application, teachable, navigation: navigate || !!miss || !!dialogue,
      ...(miss && { outcome: "miss" }),
    };
  }
  const [verb, originalKey, note] = reply;
  let key = originalKey;
  if (verb === "point") {
    if (!visual || !Array.isArray(originalKey) || !unchanged(prior)) return changed();
    const [x, y] = originalKey;
    const el = closest(atPoint(x, y), controls);
    const item = items.find((candidate) => candidate.el === el);
    if (!item?.row.navigable) return missingDestination();
    if (items.some((other) => other !== item && other.row.navigable &&
        norm(other.title) === norm(item.title) && other.region === item.region &&
        other.group === item.group)) return question("Multiple controls match. Name one.");
    key = localKey(item);
  } else if (verb === "open" && (!same(prior) ||
      (prior.entries[key - 1]?.row.navigable && !sameControl(prior.entries[key - 1], entries[key - 1])))) {
    key = liveKey(prior, key, false);
    if (!key) return notice("Page changed. Please name the control again.", true);
  }
  function paneGuidance(ambiguousOnly = false) {
    // A missing pane type or side can explain a near match. Offer the
    // exact command without authorizing a click or an ordinal shortcut.
    const action = opening ? "open" : command.match(/^(toggle|click) /)?.[1];
    if (action && target && !danger.test(target)) {
      const names = keys
        .filter((k) => {
          const { el, visibility } = entries[k - 1];
          return visibility && !closest(el, "a") && !closesPane(rows[k].label);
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
      if (commands.length > (ambiguousOnly ? 1 : 0))
        return {
          ...blocked(
            commands.length > 1 ? "ambiguous" : "name-required",
            [commands.length > 1 ? "Which pane?" : "Name the pane.", ...commands].join("\n"),
          ),
          retryHint: commands.length > 1 ? "Say one of the commands above." : "Say the command above.",
        };
    }
  }
  function missingDestination() {
    const guidance = paneGuidance();
    if (guidance) return guidance;
    const menus = entries.filter(
      ({ el, row }) =>
        row.expanded === false && viewStrips.has(el.parentNode) && chooser(el),
    );
    if (reply?.[0] === "ask" && keys.length && menus.length !== 1 && unchanged(prior)) {
      const note = reply[2];
      if (sensitive.test(note) || danger.test(note) || danger.test(command))
        return notice("Name a visible destination.", true);
      state.dialogue = { id, original: snapshot };
      return {
        dialogue: Date.now() + 20000,
        followup: true,
        text: note + '\nSay “Iris, I mean …” or Cancel within 20 seconds.',
      };
    }
    return blocked(
      "destination-hidden",
      menus.length === 1
        ? "I can’t locate that destination. Check the “" +
          menus[0].row.label +
          "” menu, then say open followed by a listed view."
        : "I can’t locate that destination. Reveal it manually, then name a visible control.",
    );
  }
  // Haiku resolves wording. Reject explicit contradictions independently
  // of label overlap, including before offering a numbered choice.
  function conflicts(k) {
    const { el, row, paneControl, visibility } = entries[k - 1];
    const name = norm(row.label);
    if (chooser(el)) return true;
    const action = documentTarget(el) ? "" : name;
    // A side can occur anywhere in a pane name. Ordinary titles can
    // also end in “panel” or start with a verb, even on expandable rows.
    const paneLabel = paneControl && panel.test(panelName(name)) &&
      (visibility || row.expanded !== undefined);
    const toggleButton = el.matches("button,[role=button]") && /^toggle /.test(action);
    // Tabs and accordions can identify their content without naming a pane.
    const destination = controlled(el);
    const controlsPane = !el.matches("[role=tab]") &&
      (destination?.matches("aside,[role=complementary]") || namedPane(destination));
    const paneWords = controlsPane || paneLabel || toggleButton ? name.split(" ") : [];
    const subject = name.replace(
      /^(go to|go|move|scroll|jump|toggle|show|open|hide|expand|collapse) (?:the )?/, "",
    );
    const [direction, ...unit] = subject.split(" ");
    const requested = request.split(" ").concat(prior.followup || []);
    function contradicts(wanted, offered) {
      if (!requested.includes(wanted)) return false;
      if (paneWords.includes(offered)) return true;
      return direction === offered &&
        (!unit.length || ` ${request} `.includes(` ${wanted} ${unit.join(" ")} `));
    }
    if (directions.some(([a, b]) => contradicts(a, b) || contradicts(b, a))) return true;
    // A disclosure can keep a fixed Show or Hide label. Let activate
    // compare the requested state with its live state before clicking.
    if (stateRequest && panelMatch(name) && controlState(el, row) !== undefined) return false;
    return (/^turn off /.test(request) && /^(open|show|expand|turn on) /.test(action)) ||
      (/^turn on /.test(request) && closesPane(action)) ||
      ((wantsOpen || /^turn on /.test(request)) && /^turn off /.test(action));
  }
  if (verb === "ask") return missingDestination();
  if (verb === "open" || verb === "point") {
    if (Object.hasOwn(rows, key) && conflicts(key)) return missingDestination();
    if (entries[key - 1]?.visibility) {
      const guidance = paneGuidance(true);
      if (guidance) return guidance;
    }
    if (!keys.includes(key))
      return notice(
        "That target isn't an enabled navigation control. Check its label or confirm the action manually.",
        true,
      );
    if (spatial) return adjacentFile(entries[key - 1]) ? activate(key) : missingDestination();
    // Recognition can also omit “dot”. Only treat the final word as an
    // extension when it matches the proposed file's suffix. Descriptions,
    // positions and project names remain ordinary contextual navigation.
    const title = entries[key - 1].title;
    if (dotted && !descriptive && !dottedPrefix(entries[key - 1]))
      return question("Please say the exact filename, including its extension.");
    const parts = fileParts(title);
    if (!descriptive && parts && target.endsWith(" " + parts[2]) &&
        norm(parts[0]) !== target)
      return question("Please say the exact filename, including its extension.");
    const duplicates = keys.filter(
      (k) =>
        rows[k].label === rows[key].label &&
        rows[k].group === rows[key].group &&
        rows[k].region === rows[key].region,
    );
    if (duplicates.length === 1) return activate(key);
    if (navigate) return askChoice(duplicates);
    return question("Multiple controls match. Please specify their position.");
  }
  if (verb === "clarify") {
    if (spatial) return missingDestination();
    // Keep the model's original screen order. Only current keys may reach
    // askChoice, which binds spoken numbers to the displayed controls.
    const proposed = new Set(key.split(",").map((s) => s.trim()).filter(Boolean));
    const originals = prior.entries.filter((item, i) =>
      item.row.navigable && proposed.has(String(i + 1)));
    const options = [];
    for (const original of originals) {
      const current = keys.find((k) => sameControl(original, entries[k - 1], true));
      if (current) options.push(current);
    }
    if (navigate && originals.length >= 2 && !options.length)
      return notice("Choices changed. Name a visible destination again.", true);
    if (navigate && (originals.length < 2 || options.some(conflicts)))
      return missingDestination();
    if (!note || sensitive.test(note))
      return notice("Please repeat the request.", true);
    if (navigate && options.length) return askChoice(options);
    return question(note);
  }
  return notice((!sensitive.test(note) && note) || "Please repeat the request.", true);
}

// Inject separately so browser and microphone feedback needs no page scan.
function showNotice(text, brief, responseId, prompt, kind = "info", retryHint) {
  if (document.hidden || !document.hasFocus() || !document.body) return false;
  const state = (globalThis.irisPage ||= {});
  state.notice?.remove();
  const dialogue = responseId && state.dialogue?.id === responseId;
  const choice = responseId && state.choice?.id === responseId ? state.choice : null;
  const waiting = dialogue || choice;
  const [label, color] = waiting
    ? [choice || state.dialogue.options ? "Waiting" : "Waiting for your answer", "#ffcf70"]
    : prompt || retryHint
      ? ["More detail needed", "#ffcf70"]
      : kind === "error"
        ? ["Error", "#ff9191"]
        : kind === "success"
          ? ["Success", "#83edb5"]
          : [responseId ? "Answer" : "Information", "#91ceff"];

  // Only Iris-generated choices and follow-ups end with a control line.
  // Never infer an action from the wording of an answer or page content.
  const lines = text.split("\n");
  const instruction = retryHint || (waiting ? lines.pop() : prompt
    ? "Say Cancel, then repeat the full request."
    : responseId ? "Say Cancel to resume dictation." : "");
  const box = document.createElement("div");
  box.popover = "manual";
  box.setAttribute("role", "status");
  box.style.cssText = `all:initial;display:flex;flex-direction:column;position:fixed;inset:12px 0 auto;
      margin:0 auto;box-sizing:border-box;width:min(608px,calc(100vw - 24px));
      max-height:min(85dvh,calc(100dvh - 24px));overflow:hidden;
      padding:12px 16px;border-radius:12px;background:#241d40;color:white;
      font:16px/1.5 system-ui;box-shadow:0 4px 24px #0004;white-space:pre-wrap;
      overflow-wrap:anywhere;pointer-events:auto;user-select:text;color-scheme:dark`;
  const close = document.createElement("button");
  close.type = "button";
  close.setAttribute("aria-label", "Dismiss Iris response");
  close.textContent = "×";
  close.style.cssText =
    "all:unset;position:absolute;right:10px;top:12px;padding:0 6px;color:white;cursor:pointer;font:22px/1 system-ui";
  const body = document.createElement("div");
  body.style.cssText = "all:unset;display:block;overflow:auto;overscroll-behavior:contain;padding-right:28px";
  const heading = document.createElement("span");
  heading.style.cssText = `all:unset;color:${color};font-weight:700`;
  // Keep supplied line breaks and numbered items. Group longer prose at
  // sentence boundaries, keeping titles and initials with the following name.
  const sentences = new Intl.Segmenter("en", { granularity: "sentence" });
  function group(line, first) {
    if (/^\d+[.)]\s/.test(line)) return line;
    let result = "", length = 0;
    for (const { segment } of sentences.segment(line)) {
      result += segment;
      length += segment.length;
      if (/\b(?:[A-Z]|Dr|Mr|Mrs|Ms|Prof|St|Mt|vs|Jr|Sr)\.\s*$/.test(segment)) continue;
      if (first && result.trimEnd().length <= 72) {
        heading.textContent += " · " + result.trimEnd();
        result = "";
      } else if (length >= 160 && !waiting) {
        result = result.trimEnd() + "\n\n";
      } else continue;
      first = false;
      length = 0;
    }
    return result.trimEnd();
  }
  heading.textContent = label;
  body.append(heading);
  lines.forEach((line, index) => {
    const content = index === 0 || (!waiting && line.length > 160)
      ? group(line, index === 0) : line;
    if (index || content) body.append("\n", content);
  });
  box.append(body, close);
  const hint = document.createElement("div");
  if (instruction) {
    hint.style.cssText = "all:unset;display:block;flex:none;margin-top:24px;border-top:1px solid #aaa1c9;padding-top:8px;font-weight:700";
    hint.textContent = instruction;
    box.append(hint);
  }
  document.body.append(box);
  box.showPopover();
  state.notice = box;
  state.noticeBody = body;
  if (responseId && !dialogue && body.scrollHeight > body.clientHeight)
    hint.textContent = "Say Scroll down or Scroll up. " + instruction;
  close.onmousedown = (event) => event.preventDefault();
  if (dialogue) {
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
    delete state.choice;
    state.response = {
      box,
      body,
      choice,
      close: dismiss,
      render(word) {
        if (!word) return { text: "Listening", keepNotice: true };
        if (["back", "cancel", "close", "escape"].includes(word)) {
          dismiss();
          return { text: "Response closed", keepNotice: true };
        }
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
  const pair = phrase?.match(/^(?:click )?(\w+) (\w+)$/);
  return (
    pair &&
    pair.slice(1).every((w) => words.includes(w)) &&
    pair[1][0] + pair[2][0]
  );
}
