import { createApp } from 'vue'
import { createVuetify } from 'vuetify'
import 'vuetify/styles'
import './style.css'
import App from './App.vue'

const vuetify = createVuetify({
  theme: {
    defaultTheme: 'serviceHealth',
    themes: {
      serviceHealth: {
        dark: false,
        colors: {
          primary: '#24735d',
          secondary: '#65736d',
          surface: '#ffffff',
          background: '#f4f6f8',
          error: '#ba433b',
          success: '#24735d',
        },
      },
    },
  },
})

createApp(App).use(vuetify).mount('#app')
