<!--
  来源参照：LeiBox `bouncy-access` (https://leibox.pantoria.cn/docs/animations/bouncy-access)
  改造说明：保留深色悬浮胶囊与克制弹性出现动效，用于作品页批量操作条与设置页底部保存条。
-->
<template>
  <Transition name="lb-float-spring">
    <div
      v-if="visible"
      class="lb-floating-bar"
      :class="{ 'is-sticky': sticky }"
      role="region"
      :aria-label="ariaLabel"
    >
      <slot />
    </div>
  </Transition>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    visible: boolean
    sticky?: boolean
    ariaLabel?: string
  }>(),
  {
    sticky: false,
    ariaLabel: '悬浮操作栏',
  },
)
</script>

<style scoped>
.lb-floating-bar {
  position: fixed;
  left: 50%;
  bottom: 20px;
  transform: translateX(-50%);
  z-index: 40;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 10px 14px 10px 18px;
  border-radius: var(--app-radius-pill);
  background: var(--app-float-bg);
  color: var(--app-float-fg);
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: var(--app-dialog-shadow);
  max-width: calc(100vw - 24px);
}

@supports (backdrop-filter: blur(12px)) {
  .lb-floating-bar {
    backdrop-filter: blur(16px);
    -webkit-backdrop-filter: blur(16px);
  }
}

.lb-floating-bar.is-sticky {
  position: sticky;
  left: auto;
  transform: none;
  bottom: 16px;
  width: 100%;
  max-width: 100%;
}

.lb-float-spring-enter-active,
.lb-float-spring-leave-active {
  transition: transform var(--app-spring), opacity 180ms ease;
}

.lb-float-spring-enter-from,
.lb-float-spring-leave-to {
  opacity: 0;
  transform: translateX(-50%) translateY(16px) scale(0.96);
}

.lb-floating-bar.is-sticky.lb-float-spring-enter-from,
.lb-floating-bar.is-sticky.lb-float-spring-leave-to {
  transform: translateY(12px) scale(0.97);
}

@media (max-width: 767px) {
  .lb-floating-bar:not(.is-sticky) {
    left: 12px;
    right: 12px;
    transform: none;
    bottom: calc(var(--app-mobile-nav-height) + env(safe-area-inset-bottom, 0px) + 12px);
    border-radius: 22px;
    padding: 10px 12px;
    flex-wrap: wrap;
    gap: 8px;
  }

  .lb-floating-bar:not(.is-sticky).lb-float-spring-enter-from,
  .lb-floating-bar:not(.is-sticky).lb-float-spring-leave-to {
    transform: translateY(16px) scale(0.96);
  }

  .lb-floating-bar.is-sticky {
    bottom: calc(var(--app-mobile-nav-height) + env(safe-area-inset-bottom, 0px) + 12px);
  }
}
</style>
