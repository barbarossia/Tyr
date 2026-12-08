import { Component, Input } from '@angular/core';
import { AssistantProps } from '@tyr/shared';

@Component({
  selector: 'tyr-assistant-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {
  @Input() snapshot: AssistantProps['snapshot'] | null = null;
  @Input() skills: AssistantProps['skills'] = [];
}
