import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import ModuleRouterView from '@/views/ModuleRouterView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/:moduleKey', name: 'module', component: ModuleRouterView, props: true },
  ],
})

export default router
