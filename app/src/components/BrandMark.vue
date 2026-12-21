<template>
  <span class="brand">
    <svg viewBox="0 0 36 36" width="36" height="36" fill="currentColor" aria-hidden="true">
      <path d="M2 12 30 1v7L2 19zM2 22l20-8v7L2 29zM2 32l10-4v5l-10 3z" />
      <path opacity=".6" d="M25 14l8-3v20l-8 3zM15 27l7-3v7l-7 3z" />
    </svg>
    <strong>Fina</strong><span>金融智库</span>
  </span>
</template>
<style scoped>
.brand {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
  color: white;
  line-height: 1;
}
svg {
  color: var(--gold);
  width: 1.75em;
  height: 1.75em;
}
strong {
  font: 600 1.65em/1 var(--serif);
  letter-spacing: -0.04em;
  margin: 0 0.45em 0 0.28em;
}
.brand span {
  font-size: 0.91em;
  font-weight: 500;
  letter-spacing: 0.09em;
}
</style>
