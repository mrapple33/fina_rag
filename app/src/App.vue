<template>
  <router-view />
</template>

<style>
:root {
  --navy: #0c2b3b;
  --ocean: #124455;
  --teal: #096960;
  --gold: #ebc987;
  --ink: #142e3d;
  --muted: #647684;
  --paper: #f5f7f9;
  --line: #e0e7eb;
  --red: #b14737;
  --serif: Georgia, 'Songti SC', 'STSong', 'SimSun', serif;
  --el-color-primary: var(--teal);
  --el-color-primary-dark-2: #07514b;
  --el-color-primary-light-3: #207971;
  --el-color-primary-light-7: #aed0cc;
  --el-color-primary-light-8: #d3e6e3;
  --el-color-primary-light-9: #eaf5f3;
  --el-color-danger: var(--red);
  --el-color-success: var(--teal);
  --el-text-color-primary: var(--ink);
  --el-text-color-regular: #384e5b;
  --el-text-color-secondary: var(--muted);
  --el-border-color: #d5dfe5;
  --el-border-color-light: var(--line);
  --el-border-radius-base: 8px;
  --el-font-family: 'Segoe UI', 'PingFang SC', 'Microsoft YaHei UI', sans-serif;
}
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
  font: 14px/1.65 var(--el-font-family);
  color: var(--ink);
  background: var(--paper);
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
}
h1,
h2,
h3,
p {
  margin: 0;
}
h1,
h2,
h3 {
  font-weight: 600;
  line-height: 1.4;
}
h1 {
  font-size: clamp(24px, 2.2vw, 32px);
}
a {
  color: var(--teal);
  text-underline-offset: 3px;
}
button,
textarea {
  font: inherit;
  color: inherit;
}
button {
  padding: 0;
  border: 0;
  background: none;
  cursor: pointer;
}
button:disabled {
  cursor: default;
  opacity: 0.56;
}
button:not(:disabled),
a {
  transition:
    color 0.16s,
    background-color 0.16s,
    border-color 0.16s;
}
:focus-visible {
  outline: 3px solid #b98c3f;
  outline-offset: 3px;
}
.el-button {
  font-family: inherit;
}
.el-message-box {
  max-width: calc(100vw - 32px);
}
.el-icon {
  vertical-align: middle;
}
.text-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  font-size: 13px;
  color: var(--teal);
}
.text-button:hover {
  color: var(--navy);
}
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
