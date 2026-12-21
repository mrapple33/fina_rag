<script setup lang="ts">
// 陆家嘴沿江轮廓。以固定的间距排布立面和水面倒影，各页沿用同一幅线稿。
import { useId } from 'vue'
const id = useId()
const towers = [
  [5, 47, 45],
  [50, 52, 81],
  [101, 22, 55],
  [125, 42, 103],
  [174, 47, 84],
  [232, 27, 118],
  [313, 35, 75],
  [350, 42, 120],
  [393, 25, 100],
  [424, 40, 155],
  [473, 48, 124],
  [532, 38, 151],
  [588, 61, 106],
  [648, 46, 74],
  [689, 36, 128],
  [734, 51, 85],
  [792, 46, 56],
]
</script>
<template>
  <svg viewBox="0 0 840 390" fill="none" stroke="currentColor" aria-hidden="true" focusable="false">
    <defs>
      <pattern :id="id + 'glass'" width="5" height="6" patternUnits="userSpaceOnUse">
        <path d="M0 0v6M1 1h3" stroke-width=".66" />
      </pattern>
      <pattern :id="id + 'bars'" width="4" height="8" patternUnits="userSpaceOnUse">
        <path d="M1 0v8" stroke-width=".75" />
      </pattern>
      <linearGradient :id="id + 'fade'" x2="0" y2="1">
        <stop stop-color="currentColor" stop-opacity=".24" />
        <stop offset="1" stop-color="currentColor" stop-opacity="0" />
      </linearGradient>
    </defs>
    <g stroke-width=".8">
      <circle cx="407" cy="188" r="118" opacity=".29" />
      <circle cx="407" cy="188" r="114" opacity=".14" />
      <path d="M55 164h261m-126-4h97m193-44h300m-170 5h96M18 219h197m423-39h190" opacity=".35" />
      <g
        v-for="([x, w, h], i) in towers"
        :key="x"
        :transform="'translate(' + x + ' 310)'"
        opacity=".44"
      >
        <path
          :d="'M0 0V-' + h + 'l' + w * 0.64 + ' -9 ' + w * 0.36 + ' 9V0Z'"
          :fill="'url(#' + id + 'glass)'"
        />
        <path :d="'M' + w * 0.64 + ' 0V-' + (h + 9) + ' M0 -' + (h - 5) + 'h' + w" />
        <path v-if="i % 3" :d="'M' + w / 2 + ' -' + h + 'v-19'" />
      </g>
    </g>
    <g :fill="'var(--sky-bg, #103646)'" stroke-linejoin="round">
      <!-- 东方明珠 -->
      <path d="M276 312l14-124 4-108 4 108 14 124h-9l-9-112-9 112zM294 88V19m-2 60V51h4v28" />
      <path d="M292 214l-48 96h-10l53-101m9 5 48 96h10l-53-101" />
      <circle cx="294" cy="199" r="27" />
      <circle cx="294" cy="107" r="18" />
      <circle cx="294" cy="65" r="6" />
      <g v-for="(r, i) in [27, 18]" :key="r" :transform="'translate(294 ' + (i ? 107 : 199) + ')'">
        <circle :r="r" :fill="'url(#' + id + 'glass)'" />
        <ellipse :rx="r + 3" ry="3" />
        <ellipse :rx="r * 0.66" :ry="r" fill="none" />
      </g>
      <path d="M288 130h12v5h-12zM288 146h12v5h-12zM288 162h12v5h-12z" />
      <!-- 金茂大厦、环球金融中心 -->
      <path
        d="M439 310V186h6v-21h4v-16h4v-14h4v-14h4v-11h4V94h4v16h4v11h4v14h4v14h4v16h4v21h6v124zM467 94V73"
      />
      <path
        v-for="n in 25"
        :key="n"
        :d="
          'M' +
          (439 + Math.max(0, n - 16) * 3) +
          ' ' +
          (310 - n * 8) +
          'h' +
          (56 - Math.max(0, n - 16) * 6)
        "
        opacity=".65"
      />
      <path d="M454 310V164h26v146" :fill="'url(#' + id + 'bars)'" />
      <path d="M505 310l15-243 40-12 15 255zM526 80l26-8 4 37-33 7z" fill-rule="evenodd" />
      <path d="M505 310l18-194 33-7 19 201z" :fill="'url(#' + id + 'glass)'" />
      <path d="M560 55l-11 255m-29-243 17 243" />
      <!-- 上海中心螺旋立面 -->
      <path d="M578 310Q616 145 600 29l39-16q39 88 30 297z" />
      <path d="M578 310Q656 147 639 13q39 88 30 297z" :fill="'url(#' + id + 'bars)'" />
      <path d="M600 29q25 12 46 2m-42 12q38 81 30 267M590 310q46-192 23-269" />
      <path
        v-for="n in 32"
        :key="n"
        :d="
          'M' +
          (604 - 26 * (n / 32) ** 2) +
          ' ' +
          (38 + n * 8.4) +
          'q19 15 ' +
          (41 + (40 * n) / 32 - 17 * (n / 32) ** 3) +
          ' -3'
        "
        opacity=".55"
        stroke-width=".8"
      />
      <!-- 江岸 -->
      <path
        d="M0 314l53-5 24-21h37v-8h57v14h22v-40l23-9 22 9v49h101v-19l20-18h43l22 18v15h51v-17l53-16 60 17v14h79v-30h42v12h24v13l96 16 11 6z"
      />
      <path d="M0 314h840M51 309h735M194 260h44m-44 6h44m101 20h85m52 1h111m81-14h41" />
      <path
        d="M57 309v-15h135v15m10 0v-37h26v37m120 0v-17h69v17m69 0v-17h93v17m95 0v-28h29v28"
        :fill="'url(#' + id + 'bars)'"
      />
    </g>
    <g opacity=".56" stroke-width=".8">
      <path
        v-for="n in 95"
        :key="n"
        :d="'M' + ((n * 173) % 792) + ' ' + (318 + ((n * 37) % 64)) + 'h' + (((n * 43) % 84) + 9)"
        :opacity="1 - ((n * 37) % 64) / 78"
      />
      <path
        d="M219 321h138l-58 73zm218 0h239l-50 86-124-33z"
        stroke="none"
        :fill="'url(#' + id + 'fade)'"
      />
    </g>
  </svg>
</template>
