// Placeholder of the «Посилки» card: the real card comes with its chosen design (plan, Task 16).
class AliExpressOrdersCard extends HTMLElement {
  setConfig(config) {
    this._config = config || {};
  }

  set hass(hass) {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: 'open' }).innerHTML = '<ha-card header="Посилки"></ha-card>';
    }
  }

  getCardSize() {
    return 3;
  }
}

if (!customElements.get('aliexpress-orders-card')) {
  customElements.define('aliexpress-orders-card', AliExpressOrdersCard);
}
