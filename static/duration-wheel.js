"use strict";

class DurationWheel {
  constructor(container, label, unit, max, onChange) {
    this.max = max;
    this.selected = 0;
    this.onChange = onChange;
    this.wheelDelta = 0;
    this.lastWheel = 0;

    this.element = document.createElement("div");
    this.element.className = "wheel";
    this.element.innerHTML = `
      <div class="wheel-track">
        <span class="wheel-neighbor" aria-hidden="true"></span>
        <div class="wheel-value">
          <input type="text" role="spinbutton" inputmode="numeric" autocomplete="off" spellcheck="false">
          <span aria-hidden="true"></span>
        </div>
        <span class="wheel-neighbor" aria-hidden="true"></span>
      </div>`;
    this.input = this.element.querySelector("input");
    this.input.setAttribute("aria-label", label);
    this.input.setAttribute("aria-valuemin", "0");
    this.input.setAttribute("aria-valuemax", String(max));
    this.element.querySelector(".wheel-value span").textContent = unit;
    [this.previous, this.next] = this.element.querySelectorAll(".wheel-neighbor");
    this.setValue(0);
    container.append(this.element);

    this.input.addEventListener("input", () => {
      if (Number.isFinite(this.value)) this.selected = this.value;
      this.render();
      this.onChange();
    });
    this.input.addEventListener("focus", () => this.input.select());
    this.input.addEventListener("blur", () => {
      if (Number.isFinite(this.value)) this.setValue(this.value);
    });
    this.input.addEventListener("keydown", event => {
      if (event.key === "Enter") event.preventDefault();
      const values = { ArrowUp: this.selected + 1, ArrowDown: this.selected - 1, Home: 0, End: this.max };
      if (!Object.hasOwn(values, event.key)) return;
      event.preventDefault();
      this.choose(values[event.key]);
    });

    this.element.addEventListener("wheel", event => this.scroll(event), { passive: false });
    this.element.addEventListener("pointerdown", event => this.startDrag(event));
    this.element.addEventListener("pointermove", event => this.moveDrag(event));
    this.element.addEventListener("pointerup", event => this.endDrag(event));
    this.element.addEventListener("pointercancel", event => this.endDrag(event));
    this.element.addEventListener("lostpointercapture", event => this.endDrag(event));
  }

  get value() {
    const text = this.input.value;
    const number = Number(text);
    return /^\d{1,2}$/.test(text) && number <= this.max ? number : NaN;
  }

  setValue(value) {
    this.selected = Math.max(0, Math.min(this.max, value));
    this.input.value = this.format(this.selected);
    this.render();
  }

  format(value) {
    return String(value).padStart(2, "0");
  }

  render() {
    const valid = Number.isFinite(this.value);
    this.input.setAttribute("aria-invalid", String(!valid));
    if (valid) this.input.setAttribute("aria-valuenow", String(this.selected));
    else this.input.removeAttribute("aria-valuenow");
    this.previous.textContent = this.selected > 0 ? this.format(this.selected - 1) : "—";
    this.next.textContent = this.selected < this.max ? this.format(this.selected + 1) : "—";
  }

  choose(value) {
    this.setValue(value);
    this.onChange();
  }

  scroll(event) {
    if (event.ctrlKey || !event.deltaY || this.input.matches(":disabled")) return;
    event.preventDefault();
    const pixelDelta = event.deltaMode === 0 ? event.deltaY : event.deltaY * 36;
    if (event.timeStamp - this.lastWheel > 180 || Math.sign(pixelDelta) !== Math.sign(this.wheelDelta)) {
      this.wheelDelta = 0;
    }
    this.lastWheel = event.timeStamp;
    this.wheelDelta += pixelDelta;
    if (Math.abs(this.wheelDelta) < 18) return;
    this.choose(this.selected + Math.sign(this.wheelDelta));
    this.wheelDelta = 0;
  }

  startDrag(event) {
    if (event.button !== 0 || !event.isPrimary || this.input.matches(":disabled")) return;
    this.drag = { id: event.pointerId, start: event.clientY, initial: this.selected, moved: false };
    if (event.pointerType !== "mouse" || event.target !== this.input) event.preventDefault();
    this.element.setPointerCapture(event.pointerId);
  }

  moveDrag(event) {
    if (this.drag?.id !== event.pointerId) return;
    const distance = this.drag.start - event.clientY;
    if (!this.drag.moved && Math.abs(distance) < 5) return;
    this.drag.moved = true;
    const step = this.element.clientHeight / 3;
    const position = Math.max(0, Math.min(this.max, this.drag.initial + distance / step));
    this.choose(Math.round(position));
    this.element.style.setProperty("--wheel-offset", `${(this.selected - position) * step}px`);
  }

  endDrag(event) {
    if (this.drag?.id !== event.pointerId) return;
    const moved = this.drag.moved;
    this.drag = null;
    this.element.style.removeProperty("--wheel-offset");
    if (event.type !== "pointerup" || moved) return;
    const rect = this.element.getBoundingClientRect();
    const row = Math.floor((event.clientY - rect.top) / (rect.height / 3));
    if (row === 1) {
      this.input.focus();
      this.input.select();
    } else {
      this.choose(this.selected + (row < 1 ? -1 : 1));
    }
  }
}
