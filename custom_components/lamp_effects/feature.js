// Keep the light tile and its native sliders. HA owns the actual effect state.
const tag = "lamp-effects-feature";
const icons = {
  Свеча: "🕯️", Камин: "🔥", Рассвет: "🌅", Переливание: "🌈", Вечеринка: "🎉",
  Candle: "🕯️", Fireplace: "🔥", Sunrise: "🌅", "Colour loop": "🌈", Party: "🎉",
};
const effectLabel = (language) => language?.startsWith("ru") ? "Эффект" : "Effect";

function effectFor(hass, context) {
  const lamp = context?.entity_id;
  if (!lamp?.startsWith("light.")) return;
  return Object.values(hass.states).find(
    (s) => s.entity_id.startsWith("select.") && s.attributes.effect_source === lamp
  );
}

class LampEffectsFeature extends HTMLElement {
  static getStubConfig() { return { type: "custom:" + tag }; }
  setConfig() {}

  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>
        :host { display: block; }
        label { display:flex; align-items:center; gap:12px; padding-inline-start:12px;
          height:var(--feature-height,42px); font-size:14px; color:var(--primary-text-color); }
        select { flex:1; min-width:0; height:100%; border:none; padding:0 12px;
          border-radius:var(--feature-border-radius,12px); cursor:pointer; font:inherit;
          font-weight:500; background:var(--secondary-background-color); color:inherit; }
        select:focus-visible { outline:2px solid var(--primary-color); outline-offset:-2px; }
      </style>
      <label><span></span><select></select></label>`;
    this.label = root.querySelector("span");
    this.menu = root.querySelector("select");
    for (const name of ["click", "pointerdown", "keydown", "touchstart"]) {
      this.addEventListener(name, (ev) => ev.stopPropagation());
    }
    this.menu.onchange = async () => {
      try {
        await this._hass.callService("select", "select_option", {
          entity_id: this.effectId, option: this.menu.value,
        });
      } catch (error) {
        this.menu.value = this._hass.states[this.effectId]?.state || "";
        this.dispatchEvent(new CustomEvent("hass-notification", {
          bubbles: true, composed: true, detail: { message: error.message || this.label.textContent },
        }));
      }
    };
  }

  set hass(value) { this._hass = value; this.render(); }
  set context(value) { this._context = value; this.render(); }

  render() {
    if (!this._hass || !this._context) return;
    const states = this._hass.states;
    let effect = states[this.effectId];
    if (!effect || effect.attributes.effect_source !== this._context.entity_id) {
      effect = effectFor(this._hass, this._context);
      this.effectId = effect?.entity_id;
    }
    const label = effectLabel(this._hass.language);
    if (effect && effect === this.previous && label === this.label.textContent) return;
    this.label.textContent = label;
    this.previous = effect;
    const options = effect?.attributes.options || [];
    const ready = options.includes(effect?.state);
    this.menu.disabled = !ready;
    const unavailable = label === "Эффект" ? "Недоступно" : "Unavailable";
    this.menu.replaceChildren(...(ready ? options : [unavailable]).map((name) =>
      new Option(icons[name] ? icons[name] + " " + name : name, name)
    ));
    if (ready) this.menu.value = effect.state;
  }
}

if (!customElements.get(tag)) {
  customElements.define(tag, LampEffectsFeature);
  (window.customCardFeatures ||= []).push({
    type: tag, name: effectLabel(document.documentElement.lang || navigator.language),
    isSupported: (hass, context) => !!effectFor(hass, context),
  });
}
