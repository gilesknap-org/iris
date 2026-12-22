// Bind speech to the editor at speech onset. Draft contents stay in the document.
function editorAction(
  id,
  text,
  autoSend,
  focusName,
  preferred,
  origin,
  retainedId,
  learned,
  speechStart,
) {
  if (origin && location.origin !== origin) return "unfocused";
  const clearAll = text?.clearAll === true;
  if (clearAll) {
    const prompt = globalThis.irisPrompt;
    if (
      prompt?.id !== id ||
      !prompt.valid() ||
      !globalThis.irisKeys?.sameTarget(id)
    )
      return "Focus or destination changed";
    prompt.close(id);
  } else if (text != null) {
    const capture = globalThis.irisCaret;
    if (capture?.id !== id) return "superseded capture";
    if (capture.reason)
      return text?.sendNow && capture.reason === "focus changed"
        ? "Could not verify focus throughout the command. Check the result before retrying"
        : capture.reason;
    if (
      capture.active !== document.activeElement ||
      capture.url !== location.href
    )
      return "focus or destination changed";
  }
  if (document.hidden) return "unfocused";
  // A visible dialog still owns speech when focus moves to browser chrome.
  const page = globalThis.irisPage;
  // A timeout or click can beat the asynchronous tab and editor lookup.
  if (page?.closedAt >= speechStart) return "closed";
  if (page?.guide?.host.isConnected) return "guide";
  if (page?.hints) return "hints";
  if (page?.response?.box.isConnected) return "response";
  const active = document.activeElement;
  if (!document.hasFocus() || !active) return "unfocused";
  if (text == null && !focusName) {
    globalThis.irisDraft?.highlight?.cancel();
    globalThis.irisKeys?.abort();
    const keys = new AbortController();
    globalThis.irisKeys = keys;
    const url = location.href;
    keys.sameTarget = (token) =>
      token === id &&
      document.activeElement === active &&
      document.hasFocus() &&
      !document.hidden &&
      location.href === url &&
      !active.matches("iframe,object,embed");
    // Bind dismissal to the visible layer at speech onset. Keep only DOM
    // references for focus restoration, never editor values.
    const popupSelector = "dialog[open],:popover-open,[role=dialog],[role=alertdialog],[aria-modal=true],[role=menu],[role=listbox]";
    const previousFocus = globalThis.irisReturnFocus ||= new WeakMap();
    const rememberFocus = globalThis.irisRememberFocus ||= (event) => {
      const layer = event.target.closest(popupSelector);
      if (layer && event.relatedTarget && !layer.contains(event.relatedTarget))
        previousFocus.set(layer, event.relatedTarget);
    };
    document.addEventListener("focusin", rememberFocus, true);
    const ownedList = (el) =>
      active.matches("[role=combobox][aria-expanded=true]") &&
      el.matches("[role=listbox]") && el.id &&
      active.getAttribute("aria-controls") === el.id;
    const layers = () => Array.from(document.querySelectorAll(popupSelector)).filter((el) => {
      if (el === globalThis.irisPage?.notice || el.closest("[hidden],[inert],[aria-hidden=true]") ||
          !el.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return false;
      // An inline listbox or menu can be permanent page content.
      if (el.matches("[role=menu],[role=listbox]") && !el.contains(active) && !ownedList(el) &&
          !el.matches(":popover-open") && !["fixed", "absolute"].includes(getComputedStyle(el).position))
        return false;
      // A fixed child can be visible while the dialog wrapper has no height.
      let r = el.getBoundingClientRect();
      if ((!r.width || !r.height) && el.contains(active)) r = active.getBoundingClientRect();
      return r.width && r.height && r.bottom > 0 && r.right > 0 &&
        r.top < innerHeight && r.left < innerWidth;
    });
    const currentPopup = () => {
      const visible = layers();
      const inner = visible.filter((el) => !visible.some((other) => el !== other && el.contains(other)));
      return inner.find(ownedList) || inner.find((el) => el.contains(active)) || (inner.length === 1 && inner[0]);
    };
    const popup = currentPopup();
    keys.dismiss = async (token) => {
      if (!keys.valid(token) || !popup || currentPopup() !== popup)
        return { error: "No clear active popup. Focus it and try again." };
      const previous = previousFocus.get(popup);
      if (popup.matches("dialog[open]")) popup.requestClose();
      else if (popup.matches(":popover-open")) popup.hidePopover();
      else {
        const target = popup.contains(active) || ownedList(popup) ? active : popup;
        target.dispatchEvent(new KeyboardEvent("keydown", {
          key: "Escape", code: "Escape", bubbles: true, cancelable: true,
        }));
      }
      // Allow a short exit animation and let the browser settle focus.
      let remaining;
      for (let i = 0; i < 10; i++) {
        await new Promise((resolve) => setTimeout(resolve, 50));
        remaining = layers();
        if (!remaining.includes(popup)) break;
      }
      if (remaining.includes(popup))
        return { error: "Popup still open. Use its dismiss control." };
      // A delayed hide can precede Chromium moving focus back to the body.
      const focused = document.activeElement;
      const stranded = focused === active && popup.contains(active) && !active.checkVisibility();
      if (previous?.isConnected && (focused === document.body || stranded) &&
          (!remaining.length || remaining.some((el) => el.contains(previous))))
        previous.focus({ preventScroll: true });
      return { text: remaining.length
        ? "Another popup remains. Say Iris close popup again."
        : "Popup closed" };
    };
    keys.valid = (token) => !keys.signal.aborted && keys.sameTarget(token);
    for (const event of [
      "blur",
      "focusin",
      "visibilitychange",
      "pointerdown",
      "keydown",
      "input",
      "pagehide",
    ])
      window.addEventListener(event, () => keys.abort(), {
        capture: true,
        signal: keys.signal,
      });
    setTimeout(() => keys.abort(), 90000);
  }
  const selection = getSelection();
  const background = active === document.body && !active.isContentEditable;
  const visible = (node) => {
    if (
      !node.checkVisibility({ visibilityProperty: true, opacityProperty: true })
    )
      return false;
    const r = node.getBoundingClientRect();
    const left = Math.max(0, r.left),
      right = Math.min(innerWidth, r.right);
    const top = Math.max(0, r.top),
      bottom = Math.min(innerHeight, r.bottom);
    if (right - left < 8 || bottom - top < 8) return false;
    const exposed = (x, y) =>
      node.contains(
        document
          .elementsFromPoint(x, y)
          .find((hit) => !globalThis.irisPage?.notice?.contains(hit)),
      );
    const x = (left + right) / 2,
      y = (top + bottom) / 2;
    if (exposed(x, y)) return true;
    // A floating control can cover the midpoint of an otherwise usable editor.
    // Keep the stricter midpoint test when inferring a target without focus.
    return (
      node === document.activeElement &&
      (exposed((left + x) / 2, y) ||
        exposed((right + x) / 2, y) ||
        exposed(x, (top + y) / 2) ||
        exposed(x, (bottom + y) / 2))
    );
  };
  const eligibleEditors = () =>
    [...document.querySelectorAll("textarea,input,[contenteditable]")].filter(
      (node) =>
        (node.matches("textarea,input")
          ? !node.matches(
              "input:is([type=button],[type=submit],[type=reset],[type=checkbox],[type=radio],[type=file],[type=image],[type=color],[type=range])",
            )
          : node.isContentEditable && !node.parentElement?.isContentEditable) &&
        !node.matches(":disabled,[readonly],[aria-readonly=true]"),
    );
  const candidates = () => eligibleEditors().filter(visible);
  // Structural hints only. Names, paths and editor contents stay out of storage.
  const shape = (node) =>
    JSON.stringify([
      node.localName,
      node.type || "",
      node.getAttribute("aria-multiline") === "true",
      ...[
        "main,[role=main]",
        "aside,[role=complementary]",
        "form,[role=form]",
        "section,[role=region]",
        "[role=group]",
        "nav",
        "header",
        "footer",
      ].map((selector) => !!node.closest(selector)),
    ]);
  const uniqueShape = (node) => {
    const signature = shape(node);
    const matches = candidates().filter((box) => shape(box) === signature);
    return matches.length === 1 && matches[0] === node ? signature : null;
  };
  const visibleDialog = () => [
    ...document.querySelectorAll(
      "dialog[open],[role=dialog],[aria-modal=true],[role=alertdialog]",
    ),
  ].findLast((node) =>
    node.checkVisibility({ visibilityProperty: true, opacityProperty: true }),
  );
  const modal = visibleDialog();
  if (text == null && !focusName)
    globalThis.irisHintEditors = (root) =>
      candidates().filter((node) => root.contains(node) && !fieldProblem(node, true));
  const reuse =
    (preferred || learned) &&
    !active.matches("input,textarea,select,iframe,[role=textbox]") &&
    !active.isContentEditable;
  const indirect = background || reuse;
  const matchesDefault = () => {
    const matches = eligibleEditors().filter((node) => shape(node) === preferred);
    // If one copy is visible, the original may still be in a hidden panel.
    // Keep every editable match for the ambiguity check, including after focus.
    if (learned && matches.some(visible)) return matches;
    return matches.filter(visible);
  };
  let el = active;
  if (focusName) {
    const names = (node) => [
      node.getAttribute("aria-label"),
      node.getAttribute("aria-placeholder"),
      node.placeholder,
      node.title,
      ...Array.from(node.labels || [], (label) => label.innerText),
      (node.getAttribute("aria-labelledby") || "")
        .split(/\s+/)
        .map((key) => document.getElementById(key)?.innerText)
        .join(" "),
      node
        .closest("section,aside,form,[role=group]")
        ?.getAttribute("aria-label"),
    ];
    const matches = candidates().filter((node) =>
      names(node).some(
        (name) =>
          name &&
          name
            .toLowerCase()
            .replace(/[^\p{L}\p{N}]+/gu, " ")
            .trim() === focusName,
      ),
    );
    if (matches.length !== 1)
      return matches.length
        ? "Several fields match. Say a unique field label"
        : "No visible field matches. Say the field label";
    el = matches[0];
  } else if (reuse) {
    const matches = matchesDefault();
    // A shadow host can hide the actual focused field from document.activeElement.
    const root =
      active.shadowRoot ||
      (active instanceof HTMLElement && chrome.dom?.openOrClosedShadowRoot(active));
    if (root?.activeElement || modal || !selection.isCollapsed)
      return "missing";
    if (learned && !matches.length) {
      // Keep local page commands available on other layouts. Never infer
      // an unrelated sole field when a known destination is unavailable.
      if (!background) return "control";
      const count = candidates().length;
      if (!count) return "none";
      if (count > 1) return "multiple";
    }
    if (matches.length !== 1) return "missing";
    el = matches[0];
  } else if (background) {
    if (!selection.isCollapsed) return "selection";
    const boxes = candidates();
    if (!boxes.length) return "none";
    if (boxes.length > 1) return "multiple";
    el = boxes[0];
  }
  const field = el.matches("textarea,input");
  if (!field && !el.isContentEditable) return "control";
  function fieldProblem(el, hint = false) {
    const field = el.matches("textarea,input");
    const dialog = visibleDialog();
    if (dialog && ((!hint && reuse) || !dialog.contains(el)))
      return "A visible dialog is outside the editor. Close it and retry";
    if (
      field
        ? !el.matches(
            "textarea,input[type=text],input[type=search],input:not([type])",
          )
        : !el.isContentEditable
    )
      return "Field type is protected or unsupported";
    if (
      el.matches(":disabled,[readonly]") ||
      el.closest("[aria-disabled=true],[aria-readonly=true]")
    )
      return "Editor is disabled or read-only";
    if (el.closest("[aria-hidden=true],[inert]"))
      return "Editor is hidden or inactive";
    if (el.closest("[role=terminal],.xterm"))
      return "Terminal input is protected";
    if (!visible(el)) return "Editor is covered or outside the visible page";
  }
  const blocked = (reason) =>
    text == null && !focusName ? { mode: "blocked", reason } : reason;
  const problem = fieldProblem(el);
  if (problem) return blocked(problem);
  // Only an explicit operation can clear a field. Literal speech is always a string.
  if (clearAll) {
    if (indirect || el !== active)
      return "Focus the editor before saying Cancel all";
    globalThis.irisCaret?.abort?.abort();
    delete globalThis.irisCaret;
    if (globalThis.irisDraft?.el === el)
      globalThis.irisDraft.cancel("field cleared");
    if (field) el.setSelectionRange(0, el.value.length);
    else selection.selectAllChildren(el);
    if (field ? el.value.length : !selection.isCollapsed)
      document.execCommand("delete");
    return (
      (field
        ? !el.value
        : !el.textContent &&
          !el.querySelector("img,[contenteditable=false]")) ||
      "Could not clear the whole field"
    );
  }
  if (focusName) {
    el.focus({ preventScroll: true });
    return document.activeElement === el ? true : "Could not focus that field";
  }
  const inside = () =>
    selection.rangeCount &&
    el.contains(selection.anchorNode) &&
    el.contains(selection.focusNode);
  if (!indirect && !field && !inside())
    return blocked("Caret outside the editor. Place it in the text and retry");
  if (indirect && field && el.selectionStart !== el.selectionEnd)
    return "selection";
  const read = () => (field ? el.value : el.innerText);
  const currentCaret = () => [
    ...(field
      ? [el.selectionStart, el.selectionEnd, el.selectionDirection]
      : []),
    selection.anchorNode,
    selection.anchorOffset,
    selection.focusNode,
    selection.focusOffset,
  ];
  const caret = currentCaret();
  const reserve = (reason) => {
    globalThis.irisEnter?.release();
    const release = () => {
      el.removeEventListener("input", release);
      clearTimeout(timer);
      if (globalThis.irisEnter?.id === id) delete globalThis.irisEnter;
    };
    const timer = setTimeout(release, 120000);
    globalThis.irisEnter = { id, el, reason, text: read(), release };
    el.addEventListener("input", release);
  };
  const prepareEnter = () => {
    for (const popup of document.querySelectorAll(
      "dialog[open],[aria-modal=true],[role=listbox]",
    )) {
      if (
        popup.checkVisibility({
          visibilityProperty: true,
          opacityProperty: true,
        }) &&
        popup.getClientRects().length
      )
        return popup.matches("[role=listbox]")
          ? "visible listbox"
          : "visible dialog";
    }
    // The page can leave text intact after Enter, even on a lost host reply.
    // Keep the reservation local and release it on the next edit.
    const previous = globalThis.irisEnter;
    if (previous?.el === el && previous.text === read())
      return previous.reason || "Enter already requested for this text";
    reserve();
    return true;
  };
  if (text?.sendNow === true) {
    if (indirect || !globalThis.irisKeys?.valid(id))
      return "Focus or input changed";
    if (caret.some((value, i) => value !== globalThis.irisCaret.caret[i]))
      return "caret changed";
    const tracked = globalThis.irisDraft;
    if (!read().trim() && tracked?.el && tracked.el !== el)
      return "focus changed";
    if (tracked?.el === el) {
      const reason = tracked.check(true);
      if (reason) return reason;
    }
    if (globalThis.irisCaret.initial !== read()) return "content changed";
    if (field ? el.selectionStart !== el.selectionEnd : !selection.isCollapsed)
      return "Deselect the text before saying Send it";
    if (!read().trim()) return "Editor is empty";
    // Some editors render their hint as a non-editable child.
    if (!field && el.querySelector("[contenteditable=false]")) {
      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        if (node.parentElement.isContentEditable && node.data.trim()) break;
      }
      if (!node) return "Editor is empty";
    }
    return prepareEnter();
  }
  const interruption = (event) => {
    if (!event) return "expired capture";
    if (event.type === "submit") return "form submission attempted";
    if (event.type === "keydown") return "keyboard activity";
    if (event.type === "pointerdown") return "pointer activity";
    if (event.type === "selectionchange") return "caret changed";
    if (/input/.test(event.type)) return "content changed";
    if (["blur", "focusin", "visibilitychange"].includes(event.type))
      return "focus changed";
    return "destination changed";
  };
  if (text == null && !focusName) {
    globalThis.irisCaret?.abort?.abort();
    // A page can clear the editor without an input event before the next Tab.
    const sent = globalThis.irisEnter;
    if (sent?.el === el && sent.text !== read()) sent.release();
    const abort = new AbortController();
    globalThis.irisCaret = {
      id,
      el,
      active,
      url: location.href,
      preference: !indirect && !modal ? uniqueShape(el) : null,
      initial: read(),
      caret,
      abort,
    };
    const clear = (event) => {
      // Speech can start before the last keystroke lands. Follow ordinary
      // typing and caret moves only inside the original focused editor.
      if (!indirect && event && document.activeElement === el) {
        const local = event.target instanceof Node && el.contains(event.target);
        if (local && event.type === "pointerdown") return;
        if (
          local &&
          event.type === "keydown" &&
          !["Enter", "Escape", "Tab"].includes(event.key) &&
          !event.ctrlKey &&
          !event.altKey &&
          !event.metaKey
        )
          return;
        if (
          local &&
          event.isTrusted &&
          [
            "insertText",
            "deleteContentBackward",
            "deleteContentForward",
          ].includes(event.inputType)
        ) {
          if (event.type === "input" && globalThis.irisCaret?.id === id)
            globalThis.irisCaret.initial = read();
          return;
        }
        if (event.type === "selectionchange") return;
      }
      // Chrome may deliver a queued selectionchange after capture.
      if (
        event?.type === "selectionchange" &&
        currentCaret().every((value, i) => value === caret[i])
      )
        return;
      abort.abort();
      if (globalThis.irisCaret?.id === id)
        globalThis.irisCaret = {
          id,
          reason: interruption(event),
        };
    };
    for (const event of ["blur", "beforeinput", "input", "keydown"])
      el.addEventListener(event, clear, { signal: abort.signal });
    for (const event of [
      "focusin",
      "keydown",
      "pointerdown",
      "selectionchange",
      "visibilitychange",
    ])
      document.addEventListener(event, clear, {
        capture: true,
        signal: abort.signal,
      });
    window.addEventListener("blur", clear, { signal: abort.signal });
    setTimeout(clear, 90000);
    return reuse ? "preferred" : background ? "sole" : "editable";
  }
  const old = globalThis.irisCaret;
  if (old.el !== el || old.active !== active || old.url !== location.href)
    return "focus or destination changed";
  if (old.initial !== read()) return "content changed";
  const collapsed = field
    ? el.selectionStart === el.selectionEnd
    : selection.isCollapsed;
  if ((indirect || !collapsed) && caret.some((v, i) => v !== old.caret[i]))
    return "selection changed";
  old.abort.abort();
  delete globalThis.irisCaret;
  if (indirect) {
    // Focus handlers can redirect focus, replace the editor or select existing text.
    el.focus({ preventScroll: true });
    const boxes = reuse ? matchesDefault() : candidates();
    if (
      document.activeElement !== el ||
      !document.hasFocus() ||
      document.hidden ||
      location.href !== old.url ||
      boxes.length !== 1 ||
      boxes[0] !== el ||
      fieldProblem(el) ||
      read() !== old.initial
    )
      return "focus or destination changed";
    if (field) {
      if (el.selectionStart !== el.selectionEnd) return "selection changed";
      el.setSelectionRange(el.value.length, el.value.length);
    } else {
      if (!inside() || !selection.isCollapsed) return "selection changed";
      selection.collapse(el, el.childNodes.length);
    }
  }
  let before;
  if (field) before = el.value.slice(0, el.selectionStart);
  else {
    const range = selection.getRangeAt(0).cloneRange();
    range.setStart(el, 0);
    before = range.toString();
  }
  const initial =
    !field && !el.textContent && !el.querySelector(":not(br,p,div,span)")
      ? ""
      : read();
  const previous = globalThis.irisDraft;
  const continuing =
    previous?.el === el &&
    previous.url === location.href &&
    previous.text === initial &&
    previous.id === retainedId &&
    !previous.recoveryOnly &&
    !previous.check() &&
    previous.end === before.length;
  function spokenPrefix(transcript, pending) {
    const words = pending ? pending + " " + transcript : transcript;
    const match = words.trim().match(/^(slash|dollar)[.,!?:;]?(?:\s+(.+))?$/i);
    if (!match) return null;
    const dollar = match[1].toLowerCase() === "dollar";
    const symbol = dollar ? "$" : "/";
    let tail = match[2] || "";
    const skill = tail.match(/^skill[.,!?:;]?(?:\s+|$)/i);
    if (skill) tail = tail.slice(skill[0].length);
    if (!tail)
      return { value: symbol, pending: match[1] + (skill ? " skill" : "") };
    if (!skill && /^the\b/i.test(tail)) return null;

    // “Dollar skill” explicitly disambiguates names that sound like money.
    if (dollar && !skill) {
      const amount =
        /^(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion)\b/i;
      const currency = /^(?:and|is|was|for|stores?|bills?|coins?|amounts?|signs?|prices?|rates?|values?|cents?)\b/i;
      if (amount.test(tail) || currency.test(tail)) return null;
    }

    // Take one command word, or up to three skill words. Punctuation,
    // a question or “please” can start the instruction earlier.
    const name = [];
    while (name.length < (skill || dollar ? 3 : 1)) {
      if (
        name.length &&
        /^(?:please|what|why|when|where|who|how|can|could|would|is|do)\b/i.test(tail)
      )
        break;
      const word = tail.match(/^([a-z][\w-]*)([.,!?:;]?)(?:\s+|$)/i);
      if (!word) break;
      name.push(word[1].toLowerCase());
      tail = tail.slice(word[0].length);
      if (word[2]) break;
    }
    if (!name.length) return null;
    // Keep the original instruction, including its final punctuation.
    return { value: symbol + name.join("-") + (tail ? " " + tail : "") };
  }

  // Only an unchanged Iris draft can complete a previously spoken symbol.
  const pending = continuing && previous.pendingPrefix;
  const spoken = !text.literal && (!initial || pending)
    ? spokenPrefix(text.transcript, pending)
    : null;
  const prefixDraft = !!(spoken || pending);
  const words = spoken ? spoken.value : text.transcript;
  const prefix =
    before && !/\s$/.test(before) && !/^[.,!?;:]/.test(words) ? " " : "";
  const wholeDraft = continuing ? previous.wholeDraft : !initial;
  const begin = continuing ? previous.begin : before.length;
  previous?.cancel?.("draft replaced");
  const addition = pending && spoken ? words.slice(1) : prefix + words;
  if (addition && !document.execCommand("insertText", false, addition))
    return "insertion rejected";
  const end = before.length + addition.length;
  const uncertain = (status) => {
    reserve("Check the insertion and send manually");
    return status;
  };
  if (location.href !== old.url || document.activeElement !== el)
    return uncertain("moved");
  if (!collapsed) return uncertain("replacement");
  if (
    !document.hasFocus() ||
    document.hidden ||
    fieldProblem(el) ||
    read() !==
    initial.slice(0, before.length) + addition + initial.slice(before.length)
  )
    return uncertain("unverified");
  if (background && !reuse) return "background";
  // A fresh, verified insertion in the focused editor starts its own timer.
  // Existing text in an indirectly selected editor still requires explicit send.
  const armed = autoSend && !prefixDraft && (!indirect || wholeDraft);
  // Rich editors can replace text nodes while preserving the same caret.
  const atEnd = (offset = end) => {
    if (field) return el.selectionStart === offset && el.selectionEnd === offset;
    if (!inside() || !selection.isCollapsed) return false;
    const range = selection.getRangeAt(0).cloneRange();
    range.setStart(el, 0);
    return range.toString().length === offset;
  };
  const abort = new AbortController();
  // Highlight the actual destination without changing page styles or focus.
  const outline = { outline: "3px solid #126451", outlineOffset: "-3px" };
  const highlight = armed ? el.animate([outline, outline], 2000) : null;
  let started = performance.now();
  const draft = {
    id,
    el,
    url: location.href,
    text: read(),
    begin,
    end,
    wholeDraft,
    pendingPrefix: spoken?.pending,
    highlight,
    check(explicit = false) {
      if (!el.isConnected || location.href !== draft.url)
        return "destination changed";
      if (
        document.hidden ||
        !document.hasFocus() ||
        document.activeElement !== el
      )
        return "focus changed";
      const completion = explicit ? draft.completion : undefined;
      if (read() !== (completion ?? draft.text)) return "content changed";
      if (!atEnd(completion?.length)) return "caret changed";
    },
    cancel(reason) {
      highlight?.cancel();
      abort.abort();
      if (globalThis.irisDraft === draft) globalThis.irisDraft = { id, reason };
    },
    pause(reason) {
      draft.paused = reason;
      if (reason === "focus changed" || reason === "caret changed")
        draft.recoveryOnly = true;
    },
    finish(action, token) {
      const reason = draft.check();
      if (reason) {
        if (reason === "focus changed" || reason === "caret changed")
          draft.pause(reason);
        else draft.cancel(reason);
        return reason;
      }
      if (action === "now" && !globalThis.irisKeys?.valid(token))
        return "Could not verify the editor throughout the command. Check the result before retrying";
      const problem = fieldProblem(el);
      if (problem) return problem;
      if (action === "erase") {
        if (draft.recoveryOnly)
          return "Focus or caret moved. Review and remove text manually";
        if (!field && !wholeDraft) {
          // Only select the verified dictation, never the surrounding rich text.
          // Rendered line breaks or embedded objects can make offsets ambiguous.
          if (
            el.textContent !== draft.text ||
            el.querySelector("br,img,[contenteditable=false]")
          )
            return "Cannot safely isolate dictation. Draft kept";
          const nodes = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
          const range = selection.getRangeAt(0).cloneRange();
          let remaining = begin;
          while (nodes.nextNode()) {
            const node = nodes.currentNode;
            if (remaining < node.length) {
              range.setStart(node, remaining);
              break;
            }
            remaining -= node.length;
          }
          if (range.toString() !== draft.text.slice(begin, end))
            return "Cannot safely isolate dictation. Draft kept";
          selection.removeAllRanges();
          selection.addRange(range);
        } else if (field) el.setSelectionRange(begin, end);
        else selection.selectAllChildren(el);
        draft.cancel("draft removed");
        return document.execCommand("delete") || "deletion rejected";
      }
      if (["send", "resume"].includes(action) && (!armed || draft.paused))
        return draft.paused || "existing text";
      if (action === "resume") {
        started = performance.now();
        highlight.play();
        return true;
      }
      const elapsed = performance.now() - started;
      if (action === "send" && (elapsed < 2000 || elapsed > 3000))
        return "outside countdown window";
      return prepareEnter();
    },
  };
  globalThis.irisDraft = draft;
  // Some editors accept Tab by setting the value without firing input.
  // Snapshot the result after the page handler, only for a fresh Send it.
  let acceptingTab;
  window.addEventListener("keydown", (event) => {
    if (event !== acceptingTab || !event.defaultPrevented) return;
    const value = read();
    if (value !== draft.text && document.activeElement === el && atEnd(value.length))
      draft.completion = value;
  }, { signal: abort.signal });
  const form = () => field ? el.form : el.closest("form");
  const navigationKey = (event) => {
    // Keep listening through keyboard activation until the form submits.
    if (
      ["Enter", " "].includes(event.key) &&
      ["submit", "image"].includes(event.target.type) &&
      event.target.form && event.target.form === form()
    ) return true;
    if (["Shift", "Control", "Alt", "Meta"].includes(event.key)) return true;
    if (event.ctrlKey || event.altKey || event.metaKey) return false;
    return [
      "Tab", "Escape", "Home", "End", "PageUp", "PageDown",
      "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    ].includes(event.key);
  };
  const invalidate = (event) => {
    // A page can handle submit itself and leave the draft text unchanged.
    if (event.type === "submit" && event.target !== form()) return;
    if (event.type === "selectionchange" && atEnd()) return;
    if (event.type === "keydown" && event.key === "Tab" && event.isTrusted &&
        !event.shiftKey && navigationKey(event) && !draft.check(true))
      acceptingTab = event;
    // Focus transitions can move the selection too. Never re-arm the timer.
    // Only a fresh command can use the snapshot after checking it again.
    highlight?.cancel();
    if (event.type === "submit") reserve("form submission attempted");
    if (event.type === "keydown" && event.key === "Enter" && document.activeElement === el)
      reserve("Enter already requested for this text");
    const notify = armed && !draft.paused;
    const reason =
      event.type === "keydown" && navigationKey(event)
        ? "navigation key"
        : interruption(event);
    if (["focus changed", "caret changed", "pointer activity", "navigation key"].includes(reason))
      draft.pause(reason);
    else draft.cancel(reason);
    if (notify)
      chrome.runtime.sendMessage({ cancelledDraft: id, reason }).catch(() => {});
  };
  for (const event of [
    "keydown",
    "pointerdown",
    "beforeinput",
    "input",
    "selectionchange",
    "submit",
    "visibilitychange",
    "pagehide",
    "popstate",
    "hashchange",
  ])
    window.addEventListener(event, invalidate, {
      capture: true,
      signal: abort.signal,
    });
  window.addEventListener("blur", invalidate, { signal: abort.signal });
  el.addEventListener("blur", invalidate, { signal: abort.signal });
  setTimeout(() => draft.cancel("draft expired"), 120000);
  return {
    status: armed ? "pending" : "draft",
    prefixDraft,
    continuing,
    // Recheck uniqueness after page input handlers have run.
    preference:
      old.preference && !visibleDialog() && uniqueShape(el) === old.preference
        ? old.preference
        : null,
  };
}

const unknownDelivery = "Enter delivery unknown. Check before sending again";

async function finishDraft(target, action, active, token) {
  const explicit = action === "explicit";
  if (explicit && target.mode !== "editable")
    return target.reason || "Focus a nonempty editor before saying Send it";
  let result;
  try {
    const [frame] = await chrome.scripting.executeScript({
      target: target.target,
      func: explicit ? editorAction : (id, action, token) => {
        const draft = globalThis.irisDraft;
        if (draft?.id !== id) return "draft tracking lost";
        return draft.reason || draft.finish(action, token);
      },
      args: explicit ? [target.id, { sendNow: true }] : [target.id, action, token ?? null],
    });
    result = frame?.result;
  } catch {
    return "document verification failed";
  }
  if (result !== true) return result || "document verification failed";
  if (action === "erase" || action === "resume") return;
  const release = () =>
    chrome.scripting.executeScript({
      target: target.target,
      func: (id) => {
        if (globalThis.irisEnter?.id === id) globalThis.irisEnter.release();
      },
      args: [target.id],
    }).catch(() => {});
  if (!active() || target.used) {
    await release();
    return "send interrupted";
  }
  // Reserve before handing Enter to the host. A lost reply isn't safe to retry.
  target.used = true;
  const status = await sendKey("Enter");
  if (status === "pressed") return;
  if (status === "unknown") return unknownDelivery;
  await release();
  target.used = false;
  return keyFailure(status);
}

async function clearField(target) {
  if (target.mode !== "editable")
    return target.reason || "Focus an editable field before saying Cancel all";
  try {
    const [frame] = await chrome.scripting.executeScript({
      target: target.target,
      func: editorAction,
      args: [target.id, { clearAll: true }],
    });
    if (frame?.result === true) return;
    return frame?.result || "Could not verify the field";
  } catch {
    return "Check the field. Could not verify removal";
  }
}

function blockedEditor() {
  return {
    mode: "blocked",
    reason: "Could not inspect the focused page. Check site access",
  };
}

async function captureEditor(started = Date.now()) {
  const [tab] = await chrome.tabs.query({
    lastFocusedWindow: true,
    active: true,
  }).catch(() => []);
  if (!tab) return blockedEditor();
  // Browser commands need the original tab even when Chrome blocks injection.
  const editor = await inspectEditor(tab, started).catch(blockedEditor);
  return { sourceTabId: tab.id, ...editor };
}

// Only the explicit pin persists across browser sessions. Each entry contains
// a structural signature, never a DOM node, label, URL path or draft text.
const learnedEditors = new Map();

async function inspectEditor(tab, started) {
  if (!/^https?:/.test(tab.url || "")) return { mode: "unsupported" };
  const id = crypto.randomUUID();
  const origin = new URL(tab.url).origin;
  const site = "editor:" + origin;
  const pinned = (await chrome.storage.local.get(site))[site];
  const learningKey = tab.incognito ? "private:" + site : site;
  const learned = !pinned && learnedEditors.has(learningKey);
  const preferred = pinned || learnedEditors.get(learningKey)?.shape || null;
  const [frame] = await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    func: editorAction,
    args: [id, null, false, null, preferred, origin, null, learned, started],
  });
  if (!frame?.result) return { mode: "unsupported" };
  return {
    id,
    site,
    learningKey,
    pinned: !!pinned,
    usingLearned: learned,
    learnedMiss: learned && ["none", "control", "multiple"].includes(frame.result),
    preferred,
    mode: frame.result.mode ?? frame.result,
    reason: frame.result.reason,
    target: { tabId: tab.id, documentIds: [frame.documentId] },
  };
}

function isBrowserCommand(command) {
  if (!command) return false;
  if (
    /^(?:set focus (?:to|on)|switch \w+ to) |^add .+ (?:panel|pane) to .+ (?:panel|pane)$/.test(
      command,
    )
  )
    return true;
  // Other relative navigation is a command when a short noun follows.
  if (/^(next|previous) [a-z]+$/.test(command)) return true;
  return (
    /^scroll (?:up|down|to top|to bottom)$|^(?:the )?(?:first|second|third|fourth|fifth)(?: one)?$/.test(
      command,
    ) ||
    (/^(?:open|click|select|focus|turn on|turn off|switch to|go to|jump to|take me to|expand|toggle) /.test(
      command,
    ) &&
      command.split(" ").length <= 10 &&
      !/\b(and|then|because|explain|implement|fix|write|change)\b/.test(
        command,
      ))
  );
}
