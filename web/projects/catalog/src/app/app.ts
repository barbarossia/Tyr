import { Component, Input } from '@angular/core';
import { CurrencyPipe } from '@angular/common';
import { CatalogProps } from '@tyr/shared';

@Component({
  imports: [CurrencyPipe],
  selector: 'tyr-catalog-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {
  @Input() products: CatalogProps['products'] = [];
  @Input() selectedProductId: CatalogProps['selectedProductId'] = null;
  @Input() loading = false;
}
