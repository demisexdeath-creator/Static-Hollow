/* Layout helpers for the phone page (no app logic here; app.js owns that).
   1. <html class="kb-open"> while the soft keyboard is up: a text field has focus AND the page got clearly
      shorter than it is at this width without the keyboard (the Android app uses adjustResize, and Chrome
      does the same thanks to interactive-widget=resizes-content). style.css then hides the tab bar, and on
      very short screens the face. Focus alone isn't enough: a checkbox or button can have focus, and the
      Back button closes the keyboard without blurring the field.
   2. When the chat log gets shorter (keyboard, Yes/No box, face size) while you were reading the newest
      message, keep the newest message in view instead of leaving it hidden under the composer. */
(function () {
  "use strict";

  const root = document.documentElement;
  const tallest = {};          // width -> the page height without the keyboard, at that width

  function typingField() {
    const e = document.activeElement;
    if (!e || e === document.body) return false;
    if (e.isContentEditable || e.tagName === "TEXTAREA") return true;
    return e.tagName === "INPUT" && !/^(checkbox|radio|button|submit|reset|range|color|file|image)$/i.test(e.type || "");
  }

  function update() {
    const w = window.innerWidth, h = window.innerHeight;
    const typing = typingField();
    const wasOpen = root.classList.contains("kb-open");
    // only learn the full height while no keyboard can be up (tapping Send moves focus off the field
    // while the keyboard is still showing: that height is not the full one)
    if ((!typing && !wasOpen) || !tallest[w] || h > tallest[w]) tallest[w] = h;
    const shorter = tallest[w] - h > Math.max(100, tallest[w] * 0.15);
    // opening needs a text field; once open it stays until the page really gets taller again, so the
    // tab bar doesn't jump back in (and move Send away) in the middle of a tap
    const open = shorter && (typing || wasOpen);
    root.classList.toggle("kb-open", open);
  }

  // Tapping Send (or the other composer buttons) keeps the focus, and so the keyboard, in the text box,
  // like a messaging app; the tap still clicks.
  const form = document.getElementById("sendForm");
  if (form) {
    const keep = (e) => {
      const b = e.target.closest && e.target.closest("button");
      if (b && b.id !== "mic" && document.activeElement && document.activeElement.id === "msg") e.preventDefault();
    };
    form.addEventListener("pointerdown", keep);
    form.addEventListener("mousedown", keep);
  }

  window.addEventListener("resize", update);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", update);
  document.addEventListener("focusin", update);
  // focusout fires before the new element has focus; check once focus has settled
  document.addEventListener("focusout", () => setTimeout(update, 0));
  update();

  // ---- keep the newest chat message in view when the log's box changes size
  const chat = document.getElementById("chat");
  if (chat && window.ResizeObserver) {
    let lastH = chat.clientHeight;
    new ResizeObserver(() => {
      const h = chat.clientHeight;
      // was the newest message in view at the old height? (60px: the same slack as app.js's nearBottom)
      const wasAtBottom = lastH > 0 && chat.scrollHeight - chat.scrollTop - lastH < 60;
      if (h && h < lastH && wasAtBottom) chat.scrollTop = chat.scrollHeight;
      lastH = h;
    }).observe(chat);
  }
})();
