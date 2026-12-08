import { createCustomElement } from '@angular/elements';
import { createApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';

const elementName = 'tyr-product-grid';

void createApplication(appConfig)
  .then((application) => {
    if (!customElements.get(elementName)) {
      customElements.define(
        elementName,
        createCustomElement(App, { injector: application.injector }),
      );
    }
  })
  .catch((error: unknown) => {
    console.error(`Failed to register ${elementName}`, error);
    throw error;
  });
