import { createRouter, createWebHistory } from "vue-router";

import DocumentUpload from "../views/DocumentUpload.vue";
import HarnessReport from "../views/HarnessReport.vue";
import KnowledgeBaseDetail from "../views/KnowledgeBaseDetail.vue";
import KnowledgeBaseList from "../views/KnowledgeBaseList.vue";
import KnowledgeChat from "../views/KnowledgeChat.vue";
import LoginPage from "../views/LoginPage.vue";
import SystemOverview from "../views/SystemOverview.vue";
import { useAuthStore } from "../stores/auth";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: LoginPage,
      meta: { public: true },
    },
    {
      path: "/",
      name: "system-overview",
      component: SystemOverview,
      meta: { requiresAuth: true },
    },
    {
      path: "/kb",
      name: "kb-list",
      component: KnowledgeBaseList,
      meta: { requiresAuth: true, permission: "kb:view" },
    },
    {
      path: "/kb/:kbId",
      name: "kb-detail",
      component: KnowledgeBaseDetail,
      meta: { requiresAuth: true, permission: "kb:view" },
    },
    {
      path: "/kb/:kbId/harness",
      name: "harness-report",
      component: HarnessReport,
      meta: { requiresAuth: true, permission: "kb:view" },
    },
    {
      path: "/upload",
      name: "document-upload",
      component: DocumentUpload,
      meta: { requiresAuth: true, permission: "document:upload" },
    },
    {
      path: "/chat",
      name: "knowledge-chat",
      component: KnowledgeChat,
      meta: { requiresAuth: true, permission: "chat:ask" },
    },
  ],
});

router.beforeEach(async (to) => {
  const auth = useAuthStore();
  if (to.meta.public) {
    if (to.name === "login" && auth.state.token) {
      const ok = auth.state.user ? true : await auth.loadCurrentUser();
      if (ok) {
        return { name: "system-overview" };
      }
    }
    return true;
  }

  if (!auth.state.token) {
    return { name: "login", query: { redirect: to.fullPath } };
  }

  if (!auth.state.user) {
    const ok = await auth.loadCurrentUser();
    if (!ok) {
      return { name: "login", query: { redirect: to.fullPath } };
    }
  }

  const permission = to.meta.permission as string | undefined;
  if (permission && !auth.hasPermission(permission)) {
    return { name: "system-overview" };
  }

  return true;
});

export default router;
