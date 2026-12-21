import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElButton,
  ElCheckbox,
  ElCheckboxGroup,
  ElDivider,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElTabPane,
  ElTabs,
  ElTag,
  ElUpload,
} from 'element-plus'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './router'

const app = createApp(App).use(createPinia()).use(router)
for (const component of [
  ElButton,
  ElCheckbox,
  ElCheckboxGroup,
  ElDivider,
  ElDropdown,
  ElDropdownItem,
  ElDropdownMenu,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElTabPane,
  ElTabs,
  ElTag,
  ElUpload,
]) {
  app.use(component)
}
app.mount('#app')
