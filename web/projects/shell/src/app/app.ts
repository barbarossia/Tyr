import { Component, CUSTOM_ELEMENTS_SCHEMA } from '@angular/core';

@Component({
  schemas: [CUSTOM_ELEMENTS_SCHEMA],
  selector: 'tyr-shell-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {
  readonly title = 'Tyr Pet Store';
}
