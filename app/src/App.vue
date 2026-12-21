<template>
  <router-view />
</template>

<style>
/* ==========================================================================
   设计令牌
   取材于金融的实际材质：钞票凹版油墨、账簿纸、黄铜印鉴。
   全站零阴影，层级只靠发丝线与底色对比建立。
   ========================================================================== */
:root {
  /* 纸与墨 */
  --paper: #f6f7f5;
  --sheet: #ffffff;
  --ink: #121714;
  --ink-2: #46514c;
  --ink-3: #7c8782;
  --rule: #dfe4e0;
  --rule-soft: #edf0ee;

  /* 松绿：主色 */
  --pine: #0e5e4e;
  --pine-deep: #0a463a;
  --pine-wash: #eaf1ee;

  /* 黄铜：只用于来源与已完成这类信任标记 */
  --brass: #9a7b33;
  --brass-wash: #f7f2e6;

  /* 语义色 */
  --moss: #2f7d57;
  --amber: #b4741c;
  --brick: #a63a2f;
  --brick-wash: #fbf1ef;

  /* 字体：拉丁与数字用 Bahnschrift，中文回落到雅黑 */
  --font-ui:
    'Bahnschrift', 'DIN Alternate', 'Microsoft YaHei UI', 'PingFang SC', 'Hiragino Sans GB',
    'Noto Sans SC', system-ui, sans-serif;

  /* 字号阶梯 */
  --t-xs: 0.75rem;
  --t-sm: 0.8125rem;
  --t-base: 0.875rem;
  --t-md: 1rem;
  --t-lg: 1.125rem;
  --t-xl: 1.375rem;
  --t-2xl: 1.75rem;

  --radius: 3px;

  /* ------------------------------------------------------------------
     Element Plus 主题覆盖
     ------------------------------------------------------------------ */
  --el-color-primary: var(--pine);
  --el-color-primary-light-3: #568e83;
  --el-color-primary-light-5: #87afa7;
  --el-color-primary-light-7: #b7cfca;
  --el-color-primary-light-8: #cfdfdc;
  --el-color-primary-light-9: #e7efed;
  --el-color-primary-dark-2: #0b4b3e;

  --el-color-success: var(--moss);
  --el-color-success-light-3: #6da689;
  --el-color-success-light-5: #97beab;
  --el-color-success-light-7: #c1d6ca;
  --el-color-success-light-8: #d5e2d9;
  --el-color-success-light-9: #eaf3ee;
  --el-color-success-dark-2: #266446;

  --el-color-warning: var(--amber);
  --el-color-warning-light-3: #ca9d60;
  --el-color-warning-light-5: #daba8e;
  --el-color-warning-light-7: #e9d6bc;
  --el-color-warning-light-8: #f0e2d0;
  --el-color-warning-light-9: #f8f1e6;
  --el-color-warning-dark-2: #905d16;

  --el-color-danger: var(--brick);
  --el-color-danger-light-3: #c1756d;
  --el-color-danger-light-5: #d39d97;
  --el-color-danger-light-7: #e5c4c1;
  --el-color-danger-light-8: #edd3d1;
  --el-color-danger-light-9: #f6eae9;
  --el-color-danger-dark-2: #852e26;
  --el-color-error: var(--brick);

  --el-text-color-primary: var(--ink);
  --el-text-color-regular: var(--ink-2);
  --el-text-color-secondary: var(--ink-3);
  --el-text-color-placeholder: #a4ada8;
  --el-text-color-disabled: #c2c9c5;

  --el-border-color: var(--rule);
  --el-border-color-light: #e8ece9;
  --el-border-color-lighter: #eef1ef;
  --el-border-color-extra-light: #f3f5f4;
  --el-border-color-dark: #cfd6d1;
  --el-border-color-darker: #bfc7c2;

  --el-fill-color: #f2f4f2;
  --el-fill-color-light: #f6f8f6;
  --el-fill-color-lighter: #fafbfa;
  --el-fill-color-extra-light: #fcfdfc;
  --el-fill-color-blank: var(--sheet);

  --el-border-radius-base: var(--radius);
  --el-border-radius-small: 2px;
  --el-border-radius-round: 999px;

  --el-font-family: var(--font-ui);
  --el-font-size-base: var(--t-base);
  --el-font-size-small: var(--t-sm);
  --el-font-size-extra-small: var(--t-xs);

  /* 悬浮层（气泡、下拉）保留极轻的投影，页面内一律不加 */
  --el-box-shadow-light: 0 1px 2px rgb(18 23 20 / 6%), 0 8px 24px rgb(18 23 20 / 8%);
  --el-box-shadow-lighter: 0 1px 2px rgb(18 23 20 / 6%);
}

/* ==========================================================================
   基础
   ========================================================================== */
*,
*::before,
*::after {
  box-sizing: border-box;
}

html,
body,
#app {
  height: 100%;
  margin: 0;
}

body {
  font-family: var(--font-ui);
  font-size: var(--t-base);
  line-height: 1.75;
  color: var(--ink);
  background: var(--paper);
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}

h1,
h2,
h3,
h4 {
  margin: 0;
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: -0.005em;
}

p {
  margin: 0;
}

a {
  color: var(--pine);
  text-underline-offset: 2px;
}

/* 数字一律等宽，列才对得齐 */
time,
.elapsed,
.score,
.cite-score,
.num {
  font-variant-numeric: tabular-nums;
}

:focus-visible {
  outline: 2px solid var(--pine);
  outline-offset: 2px;
}

/* ==========================================================================
   Element Plus 组件微调
   ========================================================================== */
.el-card {
  --el-card-border-color: var(--rule);
  --el-card-border-radius: var(--radius);
  --el-card-padding: 20px;

  background: var(--sheet);
  box-shadow: none !important;
}

.el-card__header {
  padding: 14px 20px;
  border-bottom: 1px solid var(--rule-soft);
}

.el-button {
  font-family: var(--font-ui);
  font-weight: 500;
  letter-spacing: 0.01em;
}

.el-button--primary {
  --el-button-bg-color: var(--pine);
  --el-button-border-color: var(--pine);
  --el-button-hover-bg-color: var(--pine-deep);
  --el-button-hover-border-color: var(--pine-deep);
  --el-button-active-bg-color: var(--pine-deep);
}

.el-tag {
  border-radius: 2px;
  font-weight: 500;
}

.el-input__wrapper,
.el-textarea__inner {
  box-shadow: 0 0 0 1px var(--rule) inset;
}

.el-input__wrapper.is-focus,
.el-textarea__inner:focus {
  box-shadow: 0 0 0 1px var(--pine) inset;
}

.el-divider__text {
  font-size: var(--t-xs);
  color: var(--ink-3);
  background: var(--sheet);
}

.el-empty__description p {
  color: var(--ink-3);
  font-size: var(--t-sm);
}

/* 尊重系统的减弱动效设置 */
@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
