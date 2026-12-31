## Fixed

- **The card no longer turns into "Configuration error" when a dashboard is opened while Home Assistant is starting.** The card file was served by the integration itself, so until the integration was loaded the browser got a 404, and the error stayed until the page was reloaded. The integration now copies the card to `config/www/aliexpress_orders/`, which Home Assistant serves from the first second.
- Until the integration is loaded, the card says that Home Assistant is starting instead of "not set up".

After this update restart Home Assistant. The first restart still uses the old address; from the next one on, the card is there during the start.
