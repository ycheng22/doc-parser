import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';

/** The root: the demo page at / and the working app under /app each bring their own header. */
@Component({
  selector: 'app-root',
  imports: [RouterOutlet],
  template: '<router-outlet />',
})
export class App {}
