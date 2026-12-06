<template>
  <PublishPanel v-if="meta.panel === 'publish'" :key="meta.key" />
  <ScanBatchPanel v-else-if="meta.panel === 'scan-batch'" :key="meta.key" />
  <ScanImportPanel v-else-if="meta.panel === 'scan-import'" :key="meta.key" />
  <GenericWorkbench v-else :key="meta.key" :module-key="moduleKey" />
</template>

<script setup lang="ts">
import { computed } from 'vue'

import { moduleMeta } from '@/data/modules'
import GenericWorkbench from '@/views/WorkbenchView.vue'
import PublishPanel from '@/views/panels/PublishPanel.vue'
import ScanBatchPanel from '@/views/panels/ScanBatchPanel.vue'
import ScanImportPanel from '@/views/panels/ScanImportPanel.vue'

const props = defineProps<{ moduleKey: string }>()
const meta = computed(() => moduleMeta(props.moduleKey))
</script>
