import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import ReturnClaimView from '@/views/ReturnClaimView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 退件认领单是带候选核查/证据/幂等实退的专用工作台，优先于通用模块路由
    { path: '/return_claim', name: 'return-claim', component: ReturnClaimView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
