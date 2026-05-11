<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import * as echarts from 'echarts'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'

const token = ref(localStorage.getItem('tianzexin_token') || '')
const currentUser = ref(loadUser())
const loading = ref(false)
const initialLoading = ref(false)
const activeTab = ref('概览')
const projectDialogVisible = ref(false)
const taskDialogVisible = ref(false)
const scoreDialogVisible = ref(false)
const submitDialogVisible = ref(false)
const reportUrl = ref('')
const chartRef = ref(null)
let chartInstance = null

const summary = reactive({
  project_count: 0,
  task_count: 0,
  submission_count: 0,
  average_score: 0,
  role_breakdown: {},
  task_status_breakdown: {}
})

const projects = ref([])
const submissions = ref([])
const recommendations = ref([])
const analytics = reactive({
  series: [],
  top_projects: []
})

const projectForm = reactive({
  title: '',
  description: '',
  duration: 14,
  status: '进行中'
})
const editingProjectId = ref(null)

const taskForm = reactive({
  projectId: null,
  title: '',
  description: '',
  deadline: '',
  status: '待完成'
})
const editingTaskId = ref(null)

const scoreForm = reactive({
  submissionId: null,
  score: 90,
  feedback: ''
})

const submitForm = reactive({
  taskId: null,
  content: '',
  file: null
})

const activeProject = computed(() => projects.value[0] || null)

function loadUser() {
  const raw = localStorage.getItem('tianzexin_user')
  return raw ? JSON.parse(raw) : null
}

function saveAuth(nextToken, nextUser) {
  token.value = nextToken
  currentUser.value = nextUser
  localStorage.setItem('tianzexin_token', nextToken)
  localStorage.setItem('tianzexin_user', JSON.stringify(nextUser))
}

function clearAuth() {
  token.value = ''
  currentUser.value = null
  localStorage.removeItem('tianzexin_token')
  localStorage.removeItem('tianzexin_user')
}

function authHeaders(extra = {}) {
  return {
    Authorization: `Bearer ${token.value}`,
    ...extra
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.headers || {}),
      ...(token.value ? authHeaders() : {})
    }
  })

  if (!response.ok) {
    let message = '请求失败'
    try {
      const body = await response.json()
      message = body.detail || body.message || message
    } catch {
      message = await response.text()
    }
    throw new Error(message)
  }

  const contentType = response.headers.get('content-type') || ''
  if (contentType.includes('application/pdf')) {
    return response
  }
  if (contentType.includes('application/octet-stream')) {
    return response
  }
  return response.json()
}

async function login() {
  loading.value = true
  try {
    const payload = await api('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(loginForm)
    })
    saveAuth(payload.token, payload.user)
    ElMessage.success('登录成功')
    await loadAll()
  } catch (error) {
    ElMessage.error(error.message || '登录失败')
  } finally {
    loading.value = false
  }
}

const loginForm = reactive({
  username: 'student01',
  password: '123456'
})

async function loadAll() {
  if (!token.value) return
  initialLoading.value = true
  try {
    const [summaryData, projectData, submissionData, recommendationData, analyticsData] = await Promise.all([
      api('/api/summary'),
      api('/api/projects'),
      api('/api/submissions'),
      api('/api/recommendations'),
      api('/api/analytics')
    ])
    Object.assign(summary, summaryData)
    projects.value = projectData
    submissions.value = submissionData
    recommendations.value = recommendationData
    analytics.series = analyticsData.series
    analytics.top_projects = analyticsData.top_projects
    await nextTick()
    renderChart()
  } catch (error) {
    ElMessage.error(error.message || '数据加载失败')
  } finally {
    initialLoading.value = false
  }
}

function logout() {
  clearAuth()
  ElMessage.success('已退出登录')
}

function openCreateProject() {
  editingProjectId.value = null
  projectForm.title = ''
  projectForm.description = ''
  projectForm.duration = 14
  projectForm.status = '进行中'
  projectDialogVisible.value = true
}

function openEditProject(project) {
  editingProjectId.value = project.id
  projectForm.title = project.title
  projectForm.description = project.description
  projectForm.duration = project.duration
  projectForm.status = project.status
  projectDialogVisible.value = true
}

async function saveProject() {
  try {
    if (!projectForm.title.trim() || !projectForm.description.trim()) {
      ElMessage.warning('请先补全项目名称和项目简介')
      return
    }
    const method = editingProjectId.value ? 'PUT' : 'POST'
    const url = editingProjectId.value ? `/api/projects/${editingProjectId.value}` : '/api/projects'
    await api(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(projectForm)
    })
    ElMessage.success(editingProjectId.value ? '项目已更新' : '项目已创建')
    projectDialogVisible.value = false
    await loadAll()
  } catch (error) {
    ElMessage.error(error.message || '保存失败')
  }
}

async function deleteProject(project) {
  try {
    await ElMessageBox.confirm(
      `确认删除「${project.title}」吗？删除后该项目下的任务、提交、评分和推荐记录都会一并清除。`,
      '删除确认',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '先不删除',
        type: 'warning',
        dangerouslyUseHTMLString: false
      }
    )
    await api(`/api/projects/${project.id}`, { method: 'DELETE' })
    ElMessage.success('项目已删除')
    await loadAll()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error(error.message || '删除失败')
    }
  }
}

function openCreateTask(project) {
  editingTaskId.value = null
  taskForm.projectId = project.id
  taskForm.title = ''
  taskForm.description = ''
  taskForm.deadline = ''
  taskForm.status = '待完成'
  taskDialogVisible.value = true
}

function openEditTask(task, projectId) {
  editingTaskId.value = task.id
  taskForm.projectId = projectId
  taskForm.title = task.title
  taskForm.description = task.description
  taskForm.deadline = task.deadline ? task.deadline.slice(0, 16) : ''
  taskForm.status = task.status
  taskDialogVisible.value = true
}

async function saveTask() {
  try {
    if (!taskForm.title.trim() || !taskForm.description.trim()) {
      ElMessage.warning('请先补全任务名称和任务说明')
      return
    }
    if (!taskForm.deadline) {
      ElMessage.warning('请选择截止时间')
      return
    }
    const body = {
      title: taskForm.title,
      description: taskForm.description,
      deadline: new Date(taskForm.deadline).toISOString(),
      status: taskForm.status
    }
    const method = editingTaskId.value ? 'PUT' : 'POST'
    const url = editingTaskId.value ? `/api/tasks/${editingTaskId.value}` : `/api/projects/${taskForm.projectId}/tasks`
    await api(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    })
    ElMessage.success(editingTaskId.value ? '任务已更新' : '任务已创建')
    taskDialogVisible.value = false
    await loadAll()
  } catch (error) {
    ElMessage.error(error.message || '保存任务失败')
  }
}

async function deleteTask(task) {
  try {
    await ElMessageBox.confirm(
      `确认删除任务「${task.title}」吗？删除后该任务下的提交记录也会一并清除。`,
      '删除确认',
      {
        confirmButtonText: '确认删除',
        cancelButtonText: '先不删除',
        type: 'warning'
      }
    )
    await api(`/api/tasks/${task.id}`, { method: 'DELETE' })
    ElMessage.success('任务已删除')
    await loadAll()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error(error.message || '删除失败')
    }
  }
}

function openSubmit(task) {
  submitForm.taskId = task.id
  submitForm.content = ''
  submitForm.file = null
  submitDialogVisible.value = true
}

async function submitTask() {
  try {
    if (!submitForm.content.trim()) {
      ElMessage.warning('请先填写提交说明')
      return
    }
    const formData = new FormData()
    formData.append('content', submitForm.content)
    if (submitForm.file) {
      formData.append('file', submitForm.file)
    }
    await api(`/api/tasks/${submitForm.taskId}/submit`, {
      method: 'POST',
      body: formData
    })
    ElMessage.success('提交成功')
    submitDialogVisible.value = false
    await loadAll()
  } catch (error) {
    ElMessage.error(error.message || '提交失败')
  }
}

function onFileChange(event) {
  submitForm.file = event.target.files?.[0] || null
}

function openScoreDialog(row) {
  scoreForm.submissionId = row.id
  scoreForm.score = row.score ?? 90
  scoreForm.feedback = row.feedback ?? ''
  scoreDialogVisible.value = true
}

async function saveScore() {
  try {
    if (!String(scoreForm.feedback).trim()) {
      ElMessage.warning('请先填写评语')
      return
    }
    await api(`/api/submissions/${scoreForm.submissionId}/score`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        score: Number(scoreForm.score),
        feedback: scoreForm.feedback
      })
    })
    ElMessage.success('评分已保存')
    scoreDialogVisible.value = false
    await loadAll()
  } catch (error) {
    ElMessage.error(error.message || '评分失败')
  }
}

async function downloadReport(row) {
  try {
    const response = await api(`/api/reports/submissions/${row.id}.pdf`)
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `成绩报告_${row.id}.pdf`
    link.click()
    URL.revokeObjectURL(url)
    ElMessage.success('报告已开始下载')
  } catch (error) {
    ElMessage.error(error.message || '报告下载失败')
  }
}

function renderChart() {
  if (!chartRef.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartRef.value)
  }
  chartInstance.setOption({
    backgroundColor: 'transparent',
    tooltip: { trigger: 'axis' },
    legend: { top: 8 },
    grid: { left: 28, right: 24, top: 48, bottom: 24 },
    xAxis: {
      type: 'category',
      data: analytics.series.map((item) => item.name),
      axisLabel: { rotate: 18, color: '#5f7285' }
    },
    yAxis: { type: 'value', axisLabel: { color: '#5f7285' } },
    series: [
      {
        type: 'bar',
        data: analytics.series.map((item) => item.value),
        itemStyle: {
          borderRadius: [10, 10, 0, 0],
          color: '#0f766e'
        }
      }
    ]
  })
}

function formatDate(value) {
  if (!value) return '暂无'
  return new Date(value).toLocaleString('zh-CN', { hour12: false })
}

function statusTagType(status) {
  if (status === '进行中') return 'success'
  if (status === '待完成') return 'warning'
  if (status === '已完成') return 'info'
  return 'primary'
}

function roleLabel(role) {
  return {
    admin: '管理员',
    teacher: '教师',
    student: '学生'
  }[role] || role
}

async function handleLoginOrEnter() {
  if (currentUser.value) {
    await loadAll()
    return
  }
  await login()
}

onMounted(async () => {
  if (token.value) {
    try {
      await api('/api/auth/me')
      await loadAll()
    } catch {
      clearAuth()
    }
  }
  window.addEventListener('resize', resizeChart)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', resizeChart)
  if (chartInstance) {
    chartInstance.dispose()
  }
})

function resizeChart() {
  if (chartInstance) {
    chartInstance.resize()
  }
}
</script>

<template>
  <div v-if="!currentUser" class="login-shell">
    <div class="login-card">
      <section class="login-visual">
        <div>
          <h1>天择新财经跨专业综合实训平台</h1>
          <p>
            围绕财务、市场、经营与数据分析构建真实实训闭环，支持多角色协同、任务提交、评分反馈和报告导出。
          </p>
        </div>
      
      </section>
      <section class="login-panel">
        <h2>系统登录</h2>
        <p class="section-subtitle">请输入账号和密码进入平台，所有数据都来自数据库。</p>
        <el-form label-position="top">
          <el-form-item label="账号">
            <el-input v-model="loginForm.username" placeholder="请输入账号" />
          </el-form-item>
          <el-form-item label="密码">
            <el-input v-model="loginForm.password" type="password" placeholder="请输入密码" show-password />
          </el-form-item>
          <el-button type="primary" size="large" :loading="loading" style="width: 100%" @click="handleLoginOrEnter">
            进入平台
          </el-button>
        </el-form>
      </section>
    </div>
  </div>

  <div v-else class="app-shell">
    <header class="hero">
      <div class="hero-card">
        <h1 class="hero-title">天择新财经跨专业综合实训平台</h1>
        <p class="hero-subtitle">
          {{ roleLabel(currentUser.role) }} {{ currentUser.username }}，欢迎回来。这里汇集了项目管理、任务提交、评分反馈、推荐中心和数据看板，方便你直接开展实训。
        </p>
        <div class="hero-meta">
          <el-tag type="success" effect="dark">当前身份：{{ roleLabel(currentUser.role) }}</el-tag>
          <el-tag effect="dark">专业：{{ currentUser.major }}</el-tag>
          <el-button plain @click="logout">退出登录</el-button>
        </div>
      </div>
    </header>

    <main class="content-grid">
      <section class="panel">
        <el-card shadow="never">
          <div class="metrics">
            <div class="metric">
              <p class="metric-label">实训项目</p>
              <p class="metric-value">{{ summary.project_count }}</p>
              <div class="metric-note">所有项目均来自数据库</div>
            </div>
            <div class="metric">
              <p class="metric-label">任务总数</p>
              <p class="metric-value">{{ summary.task_count }}</p>
              <div class="metric-note">包含待完成和已完成任务</div>
            </div>
            <div class="metric">
              <p class="metric-label">提交记录</p>
              <p class="metric-value">{{ summary.submission_count }}</p>
              <div class="metric-note">支持文件与文本提交</div>
            </div>
            <div class="metric">
              <p class="metric-label">平均成绩</p>
              <p class="metric-value">{{ summary.average_score.toFixed(1) }}</p>
              <div class="metric-note">由真实评分记录汇总</div>
            </div>
          </div>
        </el-card>

        <el-card shadow="never" style="margin-top: 18px">
          <el-tabs v-model="activeTab" class="main-tabs">
            <el-tab-pane label="概览" name="概览">
              <div v-if="initialLoading" class="empty-stage">
                <el-skeleton :rows="6" animated />
              </div>
              <template v-else>
                <div class="table-toolbar">
                  <el-button v-if="currentUser.role !== 'student'" type="primary" :icon="Plus" @click="openCreateProject">
                    新建项目
                  </el-button>
                  <el-tag v-for="(value, key) in summary.role_breakdown" :key="key" type="info">
                    {{ roleLabel(key) }} {{ value }} 人
                  </el-tag>
                  <el-tag v-for="(value, key) in summary.task_status_breakdown" :key="key" type="success">
                    {{ key }} {{ value }} 项
                  </el-tag>
                </div>
                <div class="list-grid">
                  <el-card v-for="project in projects" :key="project.id" class="project-card" shadow="hover">
                    <div class="project-head">
                      <div>
                        <h3 class="project-title">{{ project.title }}</h3>
                        <p class="project-desc">{{ project.description }}</p>
                      </div>
                      <div style="display: flex; gap: 8px; flex-wrap: wrap">
                        <el-tag :type="statusTagType(project.status)">{{ project.status }}</el-tag>
                        <el-tag type="info">{{ project.duration }} 天</el-tag>
                      </div>
                    </div>

                    <div class="task-box">
                      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px">
                        <strong>任务列表</strong>
                        <el-button v-if="currentUser.role !== 'student'" size="small" :icon="Plus" @click="openCreateTask(project)">
                          新建任务
                        </el-button>
                      </div>

                      <div v-if="!project.tasks || !project.tasks.length" class="empty-stage" style="min-height: 120px">
                        该项目暂时没有任务
                      </div>

                      <div v-for="task in project.tasks" :key="task.id" class="task-item">
                        <div class="task-top">
                          <p class="task-name">{{ task.title }}</p>
                          <div style="display: flex; gap: 8px; flex-wrap: wrap">
                            <el-tag type="warning">{{ task.status }}</el-tag>
                            <el-tag type="info">截止 {{ formatDate(task.deadline) }}</el-tag>
                          </div>
                        </div>
                        <p class="task-desc">{{ task.description }}</p>
                        <div style="display: flex; gap: 8px; flex-wrap: wrap; margin-top: 12px">
                          <el-button v-if="currentUser.role === 'student'" type="success" size="small" @click="openSubmit(task)">
                            提交任务
                          </el-button>
                          <el-button v-if="currentUser.role !== 'student'" size="small" @click="openEditTask(task, project.id)">
                            编辑任务
                          </el-button>
                          <el-button v-if="currentUser.role !== 'student'" type="danger" plain size="small" @click="deleteTask(task)">
                            删除任务
                          </el-button>
                        </div>
                      </div>
                    </div>

                    <div v-if="currentUser.role !== 'student'" style="margin-top: 14px; display: flex; gap: 8px; flex-wrap: wrap">
                      <el-button size="small" @click="openEditProject(project)">编辑项目</el-button>
                      <el-button size="small" type="danger" plain @click="deleteProject(project)">删除项目</el-button>
                    </div>
                  </el-card>
                </div>
              </template>
            </el-tab-pane>

            <el-tab-pane label="提交与评分" name="提交与评分">
              <p class="section-subtitle">这里可以查看所有提交记录，教师或管理员可直接给出评分和反馈，学生则只能查看自己的提交记录。</p>
              <el-table :data="submissions" stripe border style="width: 100%">
                <el-table-column prop="project_title" label="项目" min-width="160" />
                <el-table-column prop="task_title" label="任务" min-width="180" />
                <el-table-column prop="student_name" label="提交人" width="120" />
                <el-table-column prop="submitted_at" label="时间" width="180">
                  <template #default="{ row }">{{ formatDate(row.submitted_at) }}</template>
                </el-table-column>
                <el-table-column prop="score" label="评分" width="110">
                  <template #default="{ row }">{{ row.score ?? '未评分' }}</template>
                </el-table-column>
                <el-table-column prop="feedback" label="评语" min-width="220" />
                <el-table-column label="操作" width="240" fixed="right">
                  <template #default="{ row }">
                    <el-button v-if="currentUser.role !== 'student'" size="small" type="primary" @click="openScoreDialog(row)">
                      评分
                    </el-button>
                    <el-button size="small" @click="downloadReport(row)">下载报告</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <el-tab-pane label="推荐中心" name="推荐中心">
              <p class="section-subtitle">系统会根据你的专业和项目主题自动给出推荐。推荐结果已落库，可重复查看。</p>
              <div class="list-grid">
                <div v-for="item in recommendations" :key="item.id" class="rec-item">
                  <div style="display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap">
                    <strong>{{ item.project_title }}</strong>
                    <el-tag type="success">{{ item.project_status }}</el-tag>
                  </div>
                  <p style="margin: 10px 0 0; line-height: 1.7">{{ item.reason }}</p>
                  <p style="margin: 8px 0 0; color: var(--muted)">建议周期：{{ item.project_duration }} 天</p>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane label="数据看板" name="数据看板">
              <p class="section-subtitle">图表数据来源于 `data_sim` 表，展示真实聚合结果，不使用 Mock 数据。</p>
              <div class="chart-box" ref="chartRef"></div>
              <el-row :gutter="12" style="margin-top: 18px">
                <el-col :xs="24" :md="12" v-for="item in analytics.top_projects" :key="item.name">
                  <el-card shadow="never">
                    <div style="display: flex; justify-content: space-between; align-items: center">
                      <strong>{{ item.name }}</strong>
                      <el-tag type="info">{{ item.value }} 次提交</el-tag>
                    </div>
                  </el-card>
                </el-col>
              </el-row>
            </el-tab-pane>
          </el-tabs>
        </el-card>
      </section>

      <aside class="right-column">
        <el-card class="panel recommend-card" shadow="never">
          <h3 class="section-title">当前状态</h3>
          <p class="section-subtitle">
            当前账号：{{ currentUser.username }}<br />
            当前身份：{{ roleLabel(currentUser.role) }}<br />
            当前专业：{{ currentUser.major }}
          </p>
        </el-card>
        <el-card class="panel recommend-card" shadow="never">
          <h3 class="section-title">实用提示</h3>
          <p class="section-subtitle">
            1. 删除项目、任务时都会弹出确认框。<br />
            2. 学生提交后可生成 PDF 成绩报告。<br />
            3. 刷新页面后仍会保持登录状态。<br />
            4. 所有中文提示均由组件直接渲染。
          </p>
        </el-card>
      </aside>
    </main>
  </div>

  <el-dialog v-model="projectDialogVisible" :title="editingProjectId ? '编辑项目' : '新建项目'" width="560px">
    <el-form label-position="top">
      <el-form-item label="项目名称">
        <el-input v-model="projectForm.title" placeholder="请输入项目名称" />
      </el-form-item>
      <el-form-item label="项目简介">
        <el-input v-model="projectForm.description" type="textarea" :rows="4" placeholder="请输入项目简介" />
      </el-form-item>
      <el-form-item label="周期（天）">
        <el-input-number v-model="projectForm.duration" :min="1" :max="365" />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="projectForm.status" placeholder="请选择">
          <el-option label="进行中" value="进行中" />
          <el-option label="已结束" value="已结束" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="projectDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="saveProject">保存</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="taskDialogVisible" :title="editingTaskId ? '编辑任务' : '新建任务'" width="560px">
    <el-form label-position="top">
      <el-form-item label="任务名称">
        <el-input v-model="taskForm.title" placeholder="请输入任务名称" />
      </el-form-item>
      <el-form-item label="任务说明">
        <el-input v-model="taskForm.description" type="textarea" :rows="4" placeholder="请输入任务说明" />
      </el-form-item>
      <el-form-item label="截止时间">
        <el-date-picker
          v-model="taskForm.deadline"
          type="datetime"
          format="YYYY-MM-DD HH:mm"
          value-format="YYYY-MM-DDTHH:mm:ss"
          placeholder="请选择截止时间"
        />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="taskForm.status">
          <el-option label="待完成" value="待完成" />
          <el-option label="已完成" value="已完成" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="taskDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="saveTask">保存</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="scoreDialogVisible" title="评分与反馈" width="560px">
    <el-form label-position="top">
      <el-form-item label="评分（0-100）">
        <el-input-number v-model="scoreForm.score" :min="0" :max="100" :step="0.5" />
      </el-form-item>
      <el-form-item label="评语">
        <el-input v-model="scoreForm.feedback" type="textarea" :rows="5" placeholder="请输入评分反馈" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="scoreDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="saveScore">保存评分</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="submitDialogVisible" title="提交任务" width="560px">
    <el-form label-position="top">
      <el-form-item label="提交说明">
        <el-input v-model="submitForm.content" type="textarea" :rows="5" placeholder="请填写你的提交说明" />
      </el-form-item>
      <el-form-item label="附件">
        <input type="file" @change="onFileChange" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="submitDialogVisible = false">取消</el-button>
      <el-button type="primary" @click="submitTask">确认提交</el-button>
    </template>
  </el-dialog>
</template>
