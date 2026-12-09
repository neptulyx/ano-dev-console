import { createApp } from 'vue';
import OpenVue from 'openvue/config';
import ConfirmationService from 'openvue/confirmationservice';
import ToastService from 'openvue/toastservice';
import App from './App.vue';
import Alucard from './alucard.js';
import { showUiIds } from './ui-ids-overlay.js';
import 'primeicons/primeicons.css';
import './tailwind.css';
import './layout/sakai.css';
import './operator.css';

createApp(App).use(OpenVue, {
  theme: { preset: Alucard, options: { darkModeSelector: false } },
  pt: { select: { option: ({ instance, context }) => ({
    'data-ui': 'select.option',
    'data-ui-key': instance.getOptionValue(context.option),
  }) } },
  zIndex: { tooltip: 3200 },
  csp: { nonce: document.querySelector('meta[name="style-nonce"]').content },
}).use(ConfirmationService).use(ToastService).mount('#app');

showUiIds();
