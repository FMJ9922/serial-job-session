/**
 * Offline checks for the DSH bundle's Host half and panel API.
 *
 * They run without a Harness: `apply` receives a fake context that records
 * registrations, and the JSON API handlers are driven with plain Node request
 * and response doubles. `scripts/sjs.py` is never executed.
 *
 * Run with `node --test dsh/plugin.test.mjs`.
 */

import assert from 'node:assert/strict'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { Readable } from 'node:stream'
import { fileURLToPath } from 'node:url'

import {
  apply,
  buildArgs,
  buildFailureText,
  buildSkillRegistration,
  checkInstallation,
  describeCall,
  isSupportedPython,
  name,
  parseFrontMatter,
  parsePythonVersion,
  pythonEnv,
  readSettings,
  renderResultText,
  reportReminder,
  REQUIRED_RUNTIME_FILES,
  sanitizeSettings,
  settingsPath,
  writeSettings,
} from './index.js'

const PLUGIN_DIR = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.resolve(PLUGIN_DIR, '..')
const MANIFEST = JSON.parse(readFileSync(path.join(ROOT, 'package.json'), 'utf8'))

/**
 * Run a case with `DSH_PROFILE_DIR` pointed at a fresh directory.
 *
 * @param {(dir: string) => void | Promise<void>} body case body.
 */
async function withProfileDir(body) {
  const previous = process.env.DSH_PROFILE_DIR
  const dir = mkdtempSync(path.join(tmpdir(), 'sjs-profile-'))
  process.env.DSH_PROFILE_DIR = dir
  try {
    await body(dir)
  } finally {
    if (previous === undefined) delete process.env.DSH_PROFILE_DIR
    else process.env.DSH_PROFILE_DIR = previous
    rmSync(dir, { recursive: true, force: true })
  }
}

/**
 * Minimal Cordis-like context that records registrations, a Web route table and
 * the optional services the plugin waits for.
 *
 * @param {{ skills?: boolean, tools?: boolean, web?: boolean }} [options] which services exist already.
 * @returns {{ ctx: object, skills: object[], tools: object[], routes: Map<string, object> }} recorder.
 */
function fakeContext(options = {}) {
  const skills = []
  const tools = []
  const routes = new Map()
  const services = {}
  if (options.skills !== false) {
    services.skills = {
      register(registration) {
        skills.push(registration)
        return () => {}
      },
    }
  }
  if (options.tools !== false) {
    services.tools = {
      register(definition) {
        tools.push(definition)
        return () => {}
      },
    }
  }
  if (options.web !== false) {
    services.webServer = {
      register(route) {
        assert.equal(routes.has(route.path), false, `duplicate route ${route.path}`)
        routes.set(route.path, route)
        return () => routes.delete(route.path)
      },
    }
  }
  const ctx = {
    effect(callback) {
      callback()
    },
    get(key) {
      return services[key]
    },
    inject(names, callback) {
      if (!names.every((key) => services[key])) return
      callback({ ...ctx, ...services })
    },
  }
  return { ctx, skills, tools, routes }
}

/**
 * Response double that records the status and JSON body.
 *
 * @returns {{ res: object, read: () => { status: number, body: any } }} doubles.
 */
function fakeResponse() {
  const state = { status: 0, headers: {}, body: '' }
  const res = {
    writeHead(status, headers) {
      state.status = status
      Object.assign(state.headers, headers ?? {})
    },
    end(chunk) {
      state.body += chunk ?? ''
    },
  }
  return {
    res,
    read() {
      let body
      try {
        body = JSON.parse(state.body)
      } catch {
        body = state.body
      }
      return { status: state.status, headers: state.headers, body }
    },
  }
}

test('the bundle keeps one row name', () => {
  assert.equal(name, 'dsh-serial-job-session')
})

test('the installation ships every file the CLI reads at startup', () => {
  const installation = checkInstallation()
  assert.equal(installation.ok, true, `missing: ${installation.missing.join(', ')}`)
  assert.deepEqual(installation.missing, [])
  for (const relative of REQUIRED_RUNTIME_FILES) {
    assert.ok(existsSync(path.join(ROOT, relative)), `missing on disk: ${relative}`)
  }
})

test('package.json ships the integrity baseline and every runtime file', () => {
  const listed = new Set(MANIFEST.files)
  // `files` uses globs for trees, so the packed list itself is asserted by
  // `node dsh/check-pack.mjs`; here we only guard the regression that dropped
  // the baseline file from the npm tarball.
  assert.ok(listed.has('skill-integrity.json'), 'the 5.1.1 regression: the baseline must be packed')
  assert.ok(listed.has('dsh/index.js'))
  assert.ok(listed.has('dsh/client.js'))
  assert.ok(listed.has('scripts/**/*.py'), 'the CLI tree must be packed')
})

test('Python children get UTF-8 forced, independent of the console code page', () => {
  const env = pythonEnv({ PATH: 'x', PYTHONUTF8: '0' })
  assert.equal(env.PYTHONUTF8, '1')
  assert.equal(env.PYTHONIOENCODING, 'utf-8')
  assert.equal(env.PATH, 'x')
  assert.equal(pythonEnv().PYTHONUTF8, '1')
})

test('Python probe parses banners and rejects anything below 3.11', () => {
  assert.deepEqual(parsePythonVersion('Python 3.11.9'), { major: 3, minor: 11, patch: 9, text: 'Python 3.11.9' })
  assert.deepEqual(parsePythonVersion('Python 2.7.16'), { major: 2, minor: 7, patch: 16, text: 'Python 2.7.16' })
  assert.equal(parsePythonVersion('garbage'), null)
  assert.equal(isSupportedPython(parsePythonVersion('Python 3.11.9')), true)
  assert.equal(isSupportedPython(parsePythonVersion('Python 3.12.1')), true)
  assert.equal(isSupportedPython(parsePythonVersion('Python 3.10.13')), false)
  assert.equal(isSupportedPython(parsePythonVersion('Python 2.7.16')), false)
  assert.equal(isSupportedPython(null), false)
})

test('front matter parsing handles the folded description SKILL.md uses', () => {
  const text = [
    '---',
    'name: serial-job-session',
    'description: >-',
    '  第一行',
    '  第二行',
    'disable-model-invocation: true',
    'metadata:',
    '  author: 沈劢',
    '---',
    '',
    '# 标题',
    '正文',
  ].join('\n')
  const { meta, body } = parseFrontMatter(text)
  assert.equal(meta.name, 'serial-job-session')
  assert.equal(meta.description, '第一行 第二行')
  assert.equal(meta['disable-model-invocation'], 'true')
  assert.equal(body.trim(), '# 标题\n正文')
})

test('front matter parsing leaves a plain markdown body untouched', () => {
  const { meta, body } = parseFrontMatter('# 只有正文\n')
  assert.deepEqual(meta, {})
  assert.equal(body, '# 只有正文\n')
})

test('the skill registration reads the checkout SKILL.md and its root', () => {
  const skill = buildSkillRegistration()
  assert.equal(skill.name, 'serial-job-session')
  assert.equal(skill.source, 'runtime')
  assert.equal(skill.invocation.modelInvocable, true)
  assert.equal(skill.invocation.userInvocable, true)
  assert.ok(skill.description.length > 20)
  assert.ok(skill.content.includes('串行任务会话'))
  assert.equal(skill.path, path.join(ROOT, 'SKILL.md'))
  assert.equal(skill.resourceBase.kind, 'directory')
  assert.equal(skill.resourceBase.path, ROOT)
  assert.ok(existsSync(path.join(skill.resourceBase.path, 'references', 'runtime.md')))
  assert.equal(skill.metadata.version, readFileSync(path.join(ROOT, 'VERSION'), 'utf8').trim())
  assert.equal(skill.metadata.skillFrontMatter['disable-model-invocation'], 'true')
})

test('apply registers one skill, one tool and three API routes', () => {
  const { ctx, skills, tools, routes } = fakeContext()
  apply(ctx)
  assert.equal(skills.length, 1)
  assert.equal(tools.length, 1)
  assert.equal(tools[0].name, 'sjs')
  assert.deepEqual([...routes.keys()].sort(), [
    '/serial-job-session/api/probe',
    '/serial-job-session/api/settings',
    '/serial-job-session/api/state',
  ])
})

test('apply stays loadable in a profile without tools, skills or a Web carrier', () => {
  const { ctx, skills, tools, routes } = fakeContext({ skills: false, tools: false, web: false })
  assert.doesNotThrow(() => apply(ctx))
  assert.equal(skills.length, 0)
  assert.equal(tools.length, 0)
  assert.equal(routes.size, 0)
})

test('apply waits for services that mount later in the boot order', () => {
  const skills = []
  const tools = []
  const routes = new Map()
  const services = {}
  const pending = []
  const child = () => ({ ...ctx, ...services })
  const ctx = {
    effect(callback) {
      callback()
    },
    get(key) {
      return services[key]
    },
    inject(names, callback) {
      if (names.every((key) => services[key])) callback(child())
      else pending.push({ names, callback })
    },
  }

  apply(ctx)
  assert.equal(skills.length, 0, 'nothing may register before its service exists')
  assert.equal(tools.length, 0)
  assert.equal(routes.size, 0)
  assert.equal(pending.length, 3)

  services.skills = {
    register(registration) {
      skills.push(registration)
      return () => {}
    },
  }
  services.tools = {
    register(definition) {
      tools.push(definition)
      return () => {}
    },
  }
  services.webServer = {
    register(route) {
      routes.set(route.path, route)
      return () => {}
    },
  }
  for (const entry of pending.splice(0)) entry.callback(child())

  assert.equal(skills.length, 1)
  assert.equal(tools.length, 1)
  assert.equal(tools[0].name, 'sjs')
  assert.deepEqual([...routes.keys()].sort(), [
    '/serial-job-session/api/probe',
    '/serial-job-session/api/settings',
    '/serial-job-session/api/state',
  ])
})

test('the tool schema exposes every v6 subcommand and the shared options', () => {
  const { ctx, tools } = fakeContext()
  apply(ctx)
  const parameters = tools[0].parameters
  assert.deepEqual(parameters.required, ['command'])
  assert.deepEqual(parameters.properties.command.enum, [
    'init',
    'migrate',
    'context',
    'context-budget',
    'reviewer-check',
    'preflight',
    'start',
    'apply',
    'handoff',
    'check',
    'rebuild',
    'recover',
    'stats',
    'sync',
  ])
  for (const key of ['instance', 'routeKey', 'input', 'dryRun', 'human', 'extraArgs', 'threadId', 'contextLimit', 'taskOutputTokens', 'taskToolTokens', 'targetUtilizationPercent', 'acceptableMinPercent', 'acceptableMaxPercent', 'taskGroup']) {
    assert.ok(parameters.properties[key], `missing parameter ${key}`)
  }
  assert.deepEqual(parameters.properties.view.enum, ['recovery', 'full', 'summary'])
  assert.equal(parameters.properties.pointer.type, 'string')
  assert.equal(parameters.properties.keysOnly.type, 'boolean')
  assert.deepEqual(buildArgs({ command: 'context', pointer: '/parameters', keysOnly: true }, false),
    ['--pointer', '/parameters', '--keys-only', 'context'])
  assert.deepEqual(buildArgs({ command: 'handoff', view: 'recovery' }, false), ['--view', 'recovery', 'handoff'])
  assert.deepEqual(buildArgs({ command: 'context', view: 'full', pointer: '/task/contract' }, false),
    ['--view', 'full', '--pointer', '/task/contract', 'context'])
  assert.deepEqual(buildArgs({ command: 'context-budget', threadId: 'thread-1', contextLimit: 1000, taskOutputTokens: 20 }, false),
    ['--thread-id', 'thread-1', '--context-limit', '1000', '--task-output-tokens', '20', 'context-budget'])
  assert.deepEqual(buildArgs({ command: 'preflight', instance: 'workflows/demo', taskId: 'a' }, true),
    ['--instance', 'workflows/demo', '--task-id', 'a', '--input', '-', 'preflight'])
  assert.deepEqual(buildArgs({ command: 'reviewer-check', instance: 'workflows/demo' }, true),
    ['--instance', 'workflows/demo', '--input', '-', 'reviewer-check'])
})

test('argv puts options before the subcommand and maps booleans to flags', () => {
  const argv = buildArgs(
    {
      command: 'init',
      instance: 'workflows/demo',
      dryRun: true,
      human: false,
      taskId: 3,
      expectedRevision: 2,
      extraArgs: ['--append-library', ''],
    },
    true,
  )
  assert.deepEqual(argv, [
    '--instance',
    'workflows/demo',
    '--task-id',
    '3',
    '--expected-revision',
    '2',
    '--input',
    '-',
    '--dry-run',
    '--append-library',
    'init',
  ])
})

test('argv adds profile-level extra arguments before per-call ones', () => {
  const argv = buildArgs({ command: 'stats', extraArgs: ['--max-chars', '4000'] }, false, ['--since', '7'])
  assert.deepEqual(argv, ['--since', '7', '--max-chars', '4000', 'stats'])
})

test('argv drops empty values and unknown commands', () => {
  assert.deepEqual(buildArgs({ command: 'nope', instance: '', routeKey: null }, false), [])
  assert.deepEqual(buildArgs({ command: 'stats' }, false), ['stats'])
})

test('settings sanitizing clamps, trims, splits lines and de-duplicates', () => {
  const settings = sanitizeSettings({
    python: '  C:/Python/python.exe  ',
    timeoutMs: 99,
    extraArgs: ['--since\n 7 ', '', '--since\n7', ' x '],
  })
  assert.deepEqual(settings, {
    python: 'C:/Python/python.exe',
    timeoutMs: 1000,
    extraArgs: ['--since', '7', 'x'],
  })
  assert.equal(sanitizeSettings({ timeoutMs: 99_999_999 }).timeoutMs, 600_000)
  assert.deepEqual(sanitizeSettings(undefined), { python: '', timeoutMs: 120_000, extraArgs: [] })
  assert.deepEqual(sanitizeSettings({ python: 7, extraArgs: 'nope' }), {
    python: '',
    timeoutMs: 120_000,
    extraArgs: [],
  })
})

test('settings round-trip through the profile-scoped file', async () => {
  await withProfileDir((dir) => {
    assert.equal(settingsPath(), path.join(dir, 'serial-job-session.json'))
    assert.deepEqual(readSettings(), { python: '', timeoutMs: 120_000, extraArgs: [] })
    const stored = writeSettings({ python: 'python3', timeoutMs: 45_000, extraArgs: ['--append-library'] })
    assert.deepEqual(readSettings(), stored)
    assert.deepEqual(stored, { python: 'python3', timeoutMs: 45_000, extraArgs: ['--append-library'] })
    const raw = JSON.parse(readFileSync(path.join(dir, 'serial-job-session.json'), 'utf8'))
    assert.equal(raw.timeoutMs, 45_000)
  })
})

test('a corrupt settings file reads as the defaults', async () => {
  await withProfileDir((dir) => {
    writeSettings({ python: 'x' })
    const target = path.join(dir, 'serial-job-session.json')
    rmSync(target, { force: true })
    assert.deepEqual(readSettings().python, '')
  })
})

test('the state route answers the panel with settings and paths', async () => {
  await withProfileDir(async (dir) => {
    const { ctx, routes } = fakeContext()
    apply(ctx)
    writeSettings({ python: 'python3', timeoutMs: 60_000, extraArgs: ['--since', '3'] })
    const handler = routes.get('/serial-job-session/api/state').handler
    const { res, read } = fakeResponse()
    await handler({ method: 'GET', headers: {} }, res)
    const result = read()
    assert.equal(result.status, 200)
    assert.equal(result.body.ok, true)
    assert.equal(result.body.settings.python, 'python3')
    assert.equal(result.body.settingsPath, path.join(dir, 'serial-job-session.json'))
    assert.equal(result.body.skill.name, 'serial-job-session')
    assert.equal(result.body.repoRoot, ROOT)
    assert.ok(result.body.defaults && typeof result.body.defaults === 'object')
  })
})

test('the state route rejects a cross-site read', async () => {
  const { ctx, routes } = fakeContext()
  apply(ctx)
  const handler = routes.get('/serial-job-session/api/state').handler
  const { res, read } = fakeResponse()
  await handler({ method: 'GET', headers: { 'sec-fetch-site': 'cross-site' } }, res)
  assert.equal(read().status, 403)
})

test('the settings route persists a posted document and refuses bad input', async () => {
  await withProfileDir(async () => {
    const { ctx, routes } = fakeContext()
    apply(ctx)
    const handler = routes.get('/serial-job-session/api/settings').handler

    const request = Readable.from([JSON.stringify({ python: 'py', timeoutMs: 30_000, extraArgs: ['--dry-run'] })])
    request.method = 'POST'
    request.headers = { 'content-type': 'application/json', 'sec-fetch-site': 'same-origin' }
    const { res, read } = fakeResponse()
    await handler(request, res)
    assert.equal(read().status, 200)
    assert.deepEqual(readSettings(), { python: 'py', timeoutMs: 30_000, extraArgs: ['--dry-run'] })

    const wrongType = Readable.from(['{}'])
    wrongType.method = 'POST'
    wrongType.headers = { 'content-type': 'text/plain' }
    const wrongTypeResponse = fakeResponse()
    await handler(wrongType, wrongTypeResponse.res)
    assert.equal(wrongTypeResponse.read().status, 415)

    const malformed = Readable.from(['{not json'])
    malformed.method = 'POST'
    malformed.headers = { 'content-type': 'application/json' }
    const malformedResponse = fakeResponse()
    await handler(malformed, malformedResponse.res)
    assert.equal(malformedResponse.read().status, 400)
  })
})

test('result rendering prefers parsed data and truncates long output', () => {
  assert.equal(renderResultText({ data: { a: 1 }, stdout: '{"a":1}' }), '{\n  "a": 1\n}')
  assert.equal(renderResultText({ stdout: 'plain' }), 'plain')
  const long = renderResultText({ stdout: 'x'.repeat(40_000) })
  assert.ok(long.length < 40_000)
  assert.ok(long.includes('output truncated'))
})

test('plugin, skill protocol and integrity baseline share one version', () => {
  const version = readFileSync(path.join(ROOT, 'VERSION'), 'utf8').trim()
  const baseline = JSON.parse(readFileSync(path.join(ROOT, 'skill-integrity.json'), 'utf8'))
  assert.equal(MANIFEST.version, version)
  assert.equal(baseline.protocol_version, version)
})

test('the skill carries the reporting contract and its reference', () => {
  const skill = buildSkillRegistration()
  assert.ok(skill.content.includes('向人类汇报'))
  assert.ok(skill.content.includes('references/reporting.md'))
  assert.ok(existsSync(path.join(ROOT, 'references', 'reporting.md')))
})

test('the tool description requires a human-facing report', () => {
  const { ctx, tools } = fakeContext()
  apply(ctx)
  const description = tools[0].description
  assert.ok(description.includes('report'))
  assert.ok(description.includes('outcomes'))
  assert.ok(description.includes('allowed:false'))
})

test('call titles are human-readable', () => {
  assert.equal(describeCall({ command: 'init' }), 'sjs init · 创建实例')
  assert.equal(describeCall({ command: 'init', dryRun: true }), 'sjs init · 预检创建')
  assert.equal(describeCall({ command: 'start', taskId: '1' }), 'sjs start · 任务 1')
  assert.equal(describeCall({ command: 'context' }), 'sjs context · 读取当前任务')
  assert.equal(describeCall({ command: 'reviewer-check', input: { task_id: 'T' } }), 'sjs reviewer-check · 查询任务 T 的复核资格')
  assert.equal(
    describeCall({ command: 'apply', input: { operations: [{ op: 'pause' }, { op: 'release_pause' }] } }),
    'sjs apply · 暂停 · 解除暂停',
  )
  assert.equal(
    describeCall({ command: 'apply', input: { operations: [{ op: 'create', title: '修复界面' }] } }),
    'sjs apply · 创建「修复界面」',
  )
  assert.equal(
    describeCall({ command: 'apply', input: { operations: [{ op: 'create' }, { op: 'start' }] } }),
    'sjs apply · 创建 · 开工',
  )
  const { ctx, tools } = fakeContext()
  apply(ctx)
  assert.equal(tools[0].presentCall({ command: 'start', taskId: '1' }).title, 'sjs start · 任务 1')
})

test('report reminders skip duplicates and progress-only applies', () => {
  assert.match(reportReminder({ command: 'reviewer-check' }, { data: { eligible: false } }), /暂勿派工/)
  assert.equal(reportReminder({ command: 'reviewer-check' }, { data: { eligible: true } }), '')
  assert.equal(reportReminder({ command: 'apply', input: { operations: [{ op: 'progress' }] } }, { data: {} }), '')
  assert.equal(reportReminder({ command: 'apply', input: { operations: [{ op: 'create' }] } }, { data: { duplicate: true } }), '')
  assert.ok(
    reportReminder(
      { command: 'apply', input: { operations: [{ op: 'create' }] } },
      { data: { outcomes: [{ decision: { allowed: false } }] } },
    ).includes('未推进'),
  )
  assert.ok(
    reportReminder(
      { command: 'apply', input: { operations: [{ op: 'create' }] } },
      { data: { outcomes: [] } },
    ).includes('向人类汇报'),
  )
  assert.ok(reportReminder({ command: 'context' }, { data: {} }).includes('没有当前任务'))
  assert.ok(reportReminder({ command: 'init', dryRun: true }, { data: {} }).includes('创建简报'))
})

test('v6 follows CLI notices and passes a separate migration target', () => {
  const action = { command: 'apply', input: { operations: [{ op: 'report' }] } }
  assert.equal(reportReminder(action, { data: { reporting: { notify: false } } }), '')
  assert.match(reportReminder(action, { data: { reporting: { notify: true } } }), /汇报/)
  assert.deepEqual(buildArgs({ command: 'migrate', instance: 'old', target: 'new', dryRun: true }, false),
    ['--instance', 'old', '--target', 'new', '--dry-run', 'migrate'])
})

test('failure text carries targeted reporting guidance', () => {
  assert.ok(buildFailureText({ command: 'init' }, { code: 1, detail: 'DECISIONS_REQUIRED' }).includes('合并提问'))
  assert.ok(buildFailureText({ command: 'apply' }, { code: 1, detail: 'TEMPLATE_CHANGED' }).includes('rebind'))
  for (const detail of ['PAUSE_ACTIVE', 'PAUSE_RELEASE_FORBIDDEN', 'PAUSE_NOT_ACTIVE', 'STALE_PAUSE', 'PAUSE_ID_REUSED']) {
    assert.match(buildFailureText({ command: 'apply' }, { code: 1, detail }), /有权者/)
  }
  for (const detail of ['REVIEWER_NOT_INDEPENDENT', 'FRESH_REVIEWER_REQUIRED']) {
    assert.match(buildFailureText({ command: 'apply' }, { code: 1, detail }), /reviewer-check/)
  }
  assert.match(buildFailureText({ command: 'apply' }, { code: 1, detail: 'PARAMETER_CAP_EXCEEDED' }), /上限/)
  assert.ok(
    buildFailureText({ command: 'apply' }, { timedOut: true, timeoutMs: 120_000, cwd: 'x' }).includes('结果未知'),
  )
  assert.ok(buildFailureText({ command: 'apply' }, { code: 1, detail: 'boom' }).includes('命令失败'))
})
