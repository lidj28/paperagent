import { ref, onMounted, onUnmounted } from 'vue'
import type { Ref } from 'vue'
import { useObservabilityStore } from '@/stores/observability'

interface UseWebSocketOptions {
  reconnectAttempts?: number
  reconnectInterval?: number
  heartbeatInterval?: number
}

interface UseWebSocketReturn {
  connected: Ref<boolean>
  connect: () => void
  disconnect: () => void
  send: (data: unknown) => void
}

export function useWebSocket(options: UseWebSocketOptions = {}): UseWebSocketReturn {
  const {
    reconnectAttempts = 5,
    reconnectInterval = 3000,
    heartbeatInterval = 30000
  } = options

  const store = useObservabilityStore()
  const connected = ref(false)

  let ws: WebSocket | null = null
  let reconnectCount = 0
  let heartbeatTimer: ReturnType<typeof setInterval> | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null

  function getWebSocketUrl(): string {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    // 开发模式下连接后端服务器（与 vite.config.ts 代理配置一致）
    const host = import.meta.env.DEV ? 'localhost:8080' : window.location.host
    return `${protocol}//${host}/ws/observability`
  }

  function connect() {
    if (ws?.readyState === WebSocket.OPEN) {
      return
    }

    try {
      ws = new WebSocket(getWebSocketUrl())

      ws.onopen = () => {
        connected.value = true
        reconnectCount = 0
        store.setConnected(true)

        // Start heartbeat
        heartbeatTimer = setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send('ping')
          }
        }, heartbeatInterval)
      }

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data)
          if (data !== 'pong') {
            handleMessage(data)
          }
        } catch (e) {
          console.error('Failed to parse WebSocket message:', e)
        }
      }

      ws.onclose = () => {
        connected.value = false
        store.setConnected(false)
        cleanup()

        // Attempt reconnect
        if (reconnectCount < reconnectAttempts) {
          reconnectCount++
          const delay = reconnectInterval * reconnectCount
          reconnectTimer = setTimeout(connect, delay)
        }
      }

      ws.onerror = (error) => {
        console.error('WebSocket error:', error)
      }
    } catch (e) {
      console.error('Failed to connect WebSocket:', e)
    }
  }

  function disconnect() {
    cleanup()
    if (ws) {
      ws.close()
      ws = null
    }
    connected.value = false
    store.setConnected(false)
  }

  function send(data: unknown) {
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(typeof data === 'string' ? data : JSON.stringify(data))
    }
  }

  function cleanup() {
    if (heartbeatTimer) {
      clearInterval(heartbeatTimer)
      heartbeatTimer = null
    }
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
  }

  function handleMessage(data: unknown) {
    const event = data as { type: string; data: unknown }

    if (event.type === 'log') {
      store.addLog(event.data as Parameters<typeof store.addLog>[0])
    } else if (event.type.startsWith('workflow_')) {
      store.updateWorkflow(event.data as Parameters<typeof store.updateWorkflow>[0])
    }
  }

  onMounted(() => {
    connect()
  })

  onUnmounted(() => {
    disconnect()
  })

  return {
    connected,
    connect,
    disconnect,
    send
  }
}
