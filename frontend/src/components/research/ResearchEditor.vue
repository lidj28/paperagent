<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  addMemory,
  labels,
  listProjects,
  reviseMemory,
  saveProject,
  type Kind,
  type Memory,
  type Project,
  type RecordSource,
} from '@/api/research'
import { useToast } from '@/composables/useToast'
import WorkspaceDialog from '../workspace/WorkspaceDialog.vue'
import { failureReason } from '../workspace/discoveryState'
import '../workspace/discovery.css'

const props = defineProps<{ source?: RecordSource; memory?: Memory; project?: Project }>()
const emit = defineEmits<{ close: []; saved: [id: string] }>()
const toast = useToast()
const projects = ref<Project[]>([])
const loading = ref(!!props.source)
const saving = ref(false)
const error = ref('')
const loadFailed = ref(false)
const projectId = ref(props.project?.id || '')
const name = ref(props.project?.name || '')
const question = ref(props.project?.question || '')
const keywords = ref(props.project?.keywords.join('，') || '')
const active = ref(props.project?.active ?? true)
const kind = ref<Kind>(
  props.memory?.kind || (props.source?.run_id ? 'finding' : props.source?.quote ? 'excerpt' : 'note'),
)
const body = ref(props.memory?.body || props.source?.body || '')
const recording = !!props.source || !!props.memory
const editingProject = computed(() => !recording || (!!props.source && !projectId.value))
const sourceText = props.memory?.quote || props.source?.quote || props.source?.claim || ''
const isFinding = kind.value === 'finding'
const title = props.memory
  ? '编辑记录'
  : props.source
    ? '存入研究课题'
    : props.project
      ? '编辑课题'
      : '新建课题'
const action = props.memory
  ? '保存修改'
  : props.source
    ? '存入课题'
    : props.project
      ? '保存课题'
      : '创建课题'
const required = computed(() => ['note', 'question'].includes(kind.value))
const terms = computed(() =>
  Array.from(
    new Set(
      keywords.value
        .split(/[,，;；、\n]/)
        .map((t) => t.trim())
        .filter(Boolean),
    ),
  ),
)
const issue = computed(() => {
  if (editingProject.value && (terms.value.length > 20 || terms.value.some((t) => t.length > 80)))
    return '最多 20 个关键词，每个不超过 80 字。'
  if (!isFinding && sourceText.length > 4000) return '摘录超过 4000 字，请缩短选区后重试。'
  if (body.value.length > 4000) return '请将内容缩短到 4000 字以内。'
  return ''
})
const disabled = computed(
  () =>
    saving.value ||
    loading.value ||
    loadFailed.value ||
    issue.value ||
    (editingProject.value && !name.value.trim()) ||
    (recording && required.value && !body.value.trim()),
)
async function load() {
  if (!props.source) return
  error.value = ''
  loading.value = true
  try {
    const data = await listProjects()
    projects.value = data.projects
    projectId.value = data.active_project_id || projects.value[0]?.id || ''
    active.value = !projects.value.length
    loadFailed.value = false
  } catch (e) {
    error.value = failureReason(e)
    loadFailed.value = true
  } finally {
    loading.value = false
  }
}
onMounted(load)
async function save() {
  if (disabled.value) return
  saving.value = true
  error.value = ''
  try {
    if (editingProject.value) {
      const p = await saveProject(
        {
          name: name.value.trim(),
          question: question.value.trim(),
          keywords: terms.value,
          active: active.value,
        },
        props.project?.id,
      )
      if (!recording) {
        toast.success('课题已保存')
        emit('saved', p.id)
        return
      }
      projects.value.unshift(p)
      projectId.value = p.id
    }
    if (props.memory) {
      await reviseMemory(props.memory.id, { body: body.value.trim() })
      toast.success('已更新个人批注')
      emit('saved', props.memory.project_id)
    } else if (props.source) {
      const { paper_id, session_id, page, run_id, finding_id, quote, rects } = props.source
      await addMemory({
        project_id: projectId.value,
        kind: kind.value,
        body: body.value.trim(),
        paper_id,
        session_id,
        page,
        run_id,
        finding_id,
        quote,
        rects,
      })
      const project = projects.value.find((p) => p.id === projectId.value)
      toast.success('已存入「' + (project?.name || '我的研究') + '」')
      emit('saved', projectId.value)
    }
  } catch (e) {
    error.value = failureReason(e)
  } finally {
    saving.value = false
  }
}
function close() {
  if (!saving.value) emit('close')
}
</script>

<template>
  <Teleport to="body">
    <div class="paper-workspace research-layer">
      <div class="discovery">
        <WorkspaceDialog :title="title" :icon="recording ? 'bookmarks' : 'folder_open'" @close="close">
          <form id="research-editor" class="pw-form" @submit.prevent="save">
            <div v-if="recording" class="pw-note research-origin">
              <strong>{{ memory?.title || source?.title }}</strong>
              <span v-if="memory?.page || source?.page">第 {{ memory?.page || source?.page }} 页</span>
              <small v-if="isFinding">来自分析运行，保留原结论和引用位置</small>
              <blockquote v-if="sourceText">{{ sourceText }}</blockquote>
            </div>
            <span v-if="loading">读取课题中…</span>
            <button v-else-if="loadFailed" type="button" class="pw-link" @click="load">重试</button>
            <template v-else>
              <label v-if="source && projects.length"
                >保存到
                <select v-model="projectId" aria-label="保存到课题">
                  <option v-for="p in projects" :key="p.id" :value="p.id">{{ p.name }}</option>
                  <option value="">＋ 新建课题</option>
                </select>
              </label>
              <template v-if="editingProject">
                <label
                  >课题名称<input
                    v-model="name"
                    aria-label="课题名称"
                    placeholder="例如，轻量化文档理解"
                    maxlength="80"
                    required
                /></label>
                <label
                  >研究目标<input
                    v-model="question"
                    aria-label="研究目标"
                    placeholder="你想解决的具体问题（选填）"
                    maxlength="500"
                /></label>
                <label
                  >关键词<small>中英文均可，用逗号分隔</small>
                  <input
                    v-model="keywords"
                    aria-label="关键词"
                    maxlength="1620"
                    placeholder="例如，表格识别，table recognition"
                  />
                </label>
                <label class="pw-check"
                  ><input v-model="active" type="checkbox" />将本课题用于「为我推荐」</label
                >
              </template>
              <template v-if="recording">
                <div
                  v-if="source && !isFinding"
                  class="research-choice"
                  role="group"
                  aria-label="记录类型"
                >
                  <button
                    v-for="item in source.quote
                      ? (['excerpt', 'note', 'question'] as const)
                      : (['note', 'question'] as const)"
                    :key="item"
                    type="button"
                    class="pw-btn small"
                    :class="{ marked: item === kind }"
                    :aria-pressed="item === kind"
                    @click="kind = item"
                  >
                    {{ labels[item] }}
                  </button>
                </div>
                <label
                  >{{ kind === 'question' ? '待验证问题' : kind === 'note' ? '我的笔记' : '我的批注' }}
                  <textarea
                    v-model="body"
                    :aria-label="
                      kind === 'question' ? '待验证问题' : kind === 'note' ? '我的笔记' : '我的批注'
                    "
                    rows="3"
                    maxlength="4000"
                    :required="required"
                    :placeholder="
                      kind === 'question'
                        ? '还需要核对什么？'
                        : required
                          ? '写下你的观察或判断'
                          : '这段内容对你的研究有什么帮助？（选填）'
                    "
                  />
                </label>
              </template>
              <p class="pw-hint">
                保存在本机。启用课题后，按关键词和记录匹配论文，不会把笔记发送给模型。
              </p>
            </template>
            <p v-if="issue || error" class="pw-error" role="alert">{{ issue || error }}</p>
          </form>
          <template #footer>
            <button class="pw-btn" :disabled="saving" @click="close">取消</button>
            <button class="pw-btn primary" type="submit" form="research-editor" :disabled="!!disabled">
              {{ saving ? '保存中…' : action }}
            </button>
          </template>
        </WorkspaceDialog>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.research-layer,
.research-layer > .discovery {
  display: contents;
}
.research-origin {
  overflow-wrap: anywhere;
}
.research-origin blockquote {
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
  margin: 0;
  max-height: 112px;
  overflow: auto;
  padding: 4px 12px;
  border-left: 2px solid var(--accent);
}
.research-choice {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
textarea {
  display: block;
  margin-top: 7px;
  width: 100%;
  resize: vertical;
  border-radius: 7px;
  padding: 9px 12px;
  background: var(--canvas);
  color: var(--ink);
  border: 1px solid var(--line);
  font: inherit;
  line-height: 1.6;
}
textarea:focus {
  outline: 1px solid var(--accent);
}
</style>
