import { onBeforeUnmount, ref, watch } from 'vue'
import { estimateStatus } from '@/api/estimate'
import { useUserStore } from '@/stores/user'

export function useEstimateAvailability() {
  const user = useUserStore()
  const enabled = ref(false)
  const loading = ref(false)
  const failed = ref(false)
  let active: AbortController | undefined
  async function load() {
    active?.abort()
    const controller = new AbortController()
    active = controller
    enabled.value = false
    failed.value = false
    loading.value = !!user.token
    if (!loading.value) return
    try {
      const status = await estimateStatus(controller.signal)
      if (!controller.signal.aborted) enabled.value = status?.enabled === true
    } catch {
      if (!controller.signal.aborted) failed.value = true
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }
  watch(() => user.token, () => { void load() }, { immediate: true })
  onBeforeUnmount(() => active?.abort())
  return { enabled, loading, failed, load }
}
