import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/', redirect: '/projects' },
  { path: '/projects', component: () => import('./views/Projects.vue') },
  { path: '/projects/:id', component: () => import('./views/ProjectDetail.vue') },
  { path: '/acceptance', component: () => import('./views/Acceptance.vue') },
  { path: '/follow-ups', component: () => import('./views/FollowUps.vue') },
  { path: '/metrics', component: () => import('./views/Metrics.vue') },
  { path: '/settings', component: () => import('./views/Settings.vue') },
]

export default createRouter({ history: createWebHistory(), routes })
