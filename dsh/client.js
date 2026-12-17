/**
 * Browser half of the serial-job-session bundle.
 *
 * Registers one page in Settings (and the same page as the bundle's own
 * configuration in the Plugins page) that adjusts the plugin's runtime
 * parameters. It reads and writes the Host through the bundle's own JSON API and
 * never inspects another plugin's DOM or styles.
 *
 * The module is plain JavaScript: the Harness module loader calls this factory
 * lazily and supplies React through the shared module table.
 */

window.__ModuleLoader__.load({
  id: 'dsh-serial-job-session',
  factory(require) {
    const React = require('react')
    const h = React.createElement

    /** JSON API served by the Host half. */
    const API = {
      state: '/serial-job-session/api/state',
      settings: '/serial-job-session/api/settings',
      probe: '/serial-job-session/api/probe',
    }
    /** Locale namespace of this panel. */
    const LOCALE_NS = 'serialJobSession'

    const ZH = {
      sectionLabel: '串行任务',
      summary: '解释器、超时与额外 CLI 参数',
      title: '串行任务参数',
      intro:
        '这些参数作用于本机安装的 serial-job-session 插件：`sjs` 工具每次调用都会读取当前设置，保存后立即生效，不需要重启 Harness。',
      interpreter: 'Python 解释器',
      interpreterHint: '需要 Python 3.11+。先用本页设置，留空时读取 SJS_PYTHON。两者都未指定时自动探测。',
      interpreterPlaceholder: '自动探测 python3 / python / py',
      timeout: '单次调用超时（毫秒）',
      timeoutHint: '范围 1000–600000。环境变量 SJS_TIMEOUT_MS 会覆盖本设置。',
      extraArgs: '额外 CLI 参数',
      extraArgsHint: '每行一个参数，追加到每次 sjs 调用的命令行；例如 --append-library。',
      save: '保存',
      saving: '保存中…',
      saved: '已保存',
      reset: '恢复默认',
      probe: '检测环境',
      probing: '检测中…',
      probeOk: '环境可用',
      probeFail: '环境不可用',
      info: '只读信息',
      repo: '仓库目录',
      cli: 'CLI 脚本',
      skill: 'Skill 名称',
      modelInvocation: '模型按需加载',
      settingsFile: '配置文件',
      version: '版本',
      defaults: '共享默认值（创建实例时确认，此页不修改）',
      loading: '读取中…',
      loadFailed: '读取失败',
      retry: '重试',
      saveFailed: '保存失败',
      enabled: '允许',
      invalidTimeout: '超时必须是不小于 1000 的整数',
      incompleteTitle: '安装不完整',
      incompleteHint: '缺少文件：',
      incompleteFix: '。请重新安装包含 skill-integrity.json 的版本（npm 5.1.2 或更新），或改用 GitHub / 本地目录安装。',
      aboutTitle: '这个插件是什么',
      positioning: '让 AI 编程助手在授权范围内自主推进长期工程，遇到阻碍时复核方向，跨会话恢复进度，并独立核验交付结果。',
      problemsTitle: '谁负责什么',
      problem1: '用户确定目标、允许使用的路径和工具、必确认事项及停止条件。',
      problem2: '执行 Agent 围绕一个可验收的结果，连续完成调查、实现、自检和证据整理。',
      problem3: '主 Agent 在反复失败、证据冲突或需要引入长期依赖时复核方向。',
      problem4: '主 Agent 独立核验当前版本。参与过实现时，交由其他合格评审者验收。',
      fitTitle: '适合与不适合',
      fitGood: '适合跨会话的重构、迁移和批量修复，尤其是需要交接或复验的工作。',
      fitBad: '临时问答和一次性小改动通常无需建卡。',
      usageTitle: '怎么用',
      usage1: '明确调用 serial-job-session，用 init 和 dryRun=true 预览目标、停点和授权。',
      usage2: '用口令续接，如「preview：继续本地预览」。先读 context 摘要，行动前核对完整任务。',
      usage3: '验收前用 reviewer-check 核对资格，逐项查验当前候选的原始证据。',
      usage4: '在项目中选择极简、关键节点（默认）或详细汇报。汇报频率不改变审批或验收要求。',
      usage5: '本页面板只设置工具参数，保存后下次调用生效。',
      note1: '注意：不要把仓库同时复制进 ~/.dsh/skills，同名会遮蔽插件注册。',
      note2: '注意：首次安装后需要重启一次 Harness，插件页才会加载这段说明与参数区。',
      learnMore: '完整介绍',
      learnMoreZh: '中文说明',
      learnMoreEn: 'English guide',
    }

    const EN = {
      sectionLabel: 'Serial Jobs',
      summary: 'Interpreter, timeout and extra CLI arguments',
      title: 'Serial Job Session parameters',
      intro:
        'These parameters belong to the serial-job-session plugin installed here. The `sjs` tool reads them on every call, so a save applies immediately without restarting the Harness.',
      interpreter: 'Python interpreter',
      interpreterHint: 'Requires Python 3.11+. This setting takes priority over SJS_PYTHON. Leave both unset to enable automatic detection.',
      interpreterPlaceholder: 'Auto-detect python3 / python / py',
      timeout: 'Call timeout (ms)',
      timeoutHint: '1000–600000. The SJS_TIMEOUT_MS environment variable overrides this setting.',
      extraArgs: 'Extra CLI arguments',
      extraArgsHint: 'One argument per line, appended to every sjs call, for example --append-library.',
      save: 'Save',
      saving: 'Saving…',
      saved: 'Saved',
      reset: 'Reset',
      probe: 'Check environment',
      probing: 'Checking…',
      probeOk: 'Environment ready',
      probeFail: 'Environment unavailable',
      info: 'Read-only information',
      repo: 'Repository',
      cli: 'CLI script',
      skill: 'Skill name',
      modelInvocation: 'On-demand model loading',
      settingsFile: 'Settings file',
      version: 'Version',
      defaults: 'Shared defaults (confirmed at creation; not edited here)',
      loading: 'Loading…',
      loadFailed: 'Read failed',
      retry: 'Retry',
      saveFailed: 'Save failed',
      enabled: 'allowed',
      invalidTimeout: 'Timeout must be an integer of at least 1000',
      incompleteTitle: 'Installation incomplete',
      incompleteHint: 'Missing files: ',
      incompleteFix: '. Reinstall a release that ships skill-integrity.json (npm 5.1.2 or newer), or use the GitHub / local-directory install.',
      aboutTitle: 'What this plugin is',
      positioning: 'A workflow for AI coding agents to run long projects within agreed limits, correct course, resume across sessions, and verify results independently.',
      problemsTitle: 'Who does what',
      problem1: 'You set the goal, allowed paths and tools, required approvals and stopping point.',
      problem2: 'The executing agent investigates, implements, tests and collects evidence for one deliverable.',
      problem3: 'The lead revisits the approach after repeated failures, conflicting evidence or a proposed long-term dependency.',
      problem4: 'The lead checks the current candidate independently. If the lead contributed, another eligible reviewer takes over.',
      fitTitle: 'When to use it',
      fitGood: 'Use it for refactors, migrations and batches of fixes that span sessions or need independent verification.',
      fitBad: 'Quick questions and one-off edits rarely need a workflow.',
      usageTitle: 'How to use it',
      usage1: 'Invoke serial-job-session and preview the goal, stopping point and permissions with init and dryRun=true.',
      usage2: 'Resume with a phrase like “preview：continue the local preview”. Read the context summary, then check the full task before acting.',
      usage3: 'Check reviewer eligibility with reviewer-check and verify each required item against the current candidate.',
      usage4: 'Choose minimal, milestone (default) or detailed updates per project. Approval and review requirements stay the same.',
      usage5: 'This panel controls tool settings. Changes apply on the next call.',
      note1: 'Note: do not also copy this repository into ~/.dsh/skills — a same-named entry shadows the bundle registration.',
      note2: 'Note: after the first installation the Harness needs one restart before this page and its settings load.',
      learnMore: 'Full introduction',
      learnMoreZh: '中文说明',
      learnMoreEn: 'English guide',
    }

    /** Styles rendered inside the component, so unmounting removes them. */
    const CSS = `
.sjs-panel { display: flex; flex-direction: column; gap: 18px; max-width: 760px; color: var(--dsw-alias-label-primary); font-size: 13px; }
.sjs-panel h2 { margin: 0; font-size: 16px; font-weight: 600; }
.sjs-intro { margin: 0; color: var(--dsw-alias-label-secondary); line-height: 1.6; }
.sjs-positioning { margin: 0; color: var(--dsw-alias-label-primary); line-height: 1.65; font-weight: 500; }
.sjs-subtitle { margin: 4px 0 0; font-size: 12px; font-weight: 600; color: var(--dsw-alias-label-secondary); }
.sjs-list { margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; line-height: 1.6; }
.sjs-link { color: var(--dsw-alias-brand-primary); text-decoration: none; }
.sjs-link:hover { text-decoration: underline; }
.sjs-group { display: flex; flex-direction: column; gap: 12px; padding: 16px; border: 1px solid var(--dsw-alias-border-l1); border-radius: 10px; background: var(--dsw-alias-bg-layer-1); }
.sjs-group-title { margin: 0 0 2px; font-size: 13px; font-weight: 600; }
.sjs-field { display: flex; flex-direction: column; gap: 6px; }
.sjs-field label { color: var(--dsw-alias-label-primary); font-weight: 500; }
.sjs-field input, .sjs-field textarea {
  box-sizing: border-box; width: 100%; padding: 7px 9px; border-radius: 6px;
  border: 1px solid var(--dsw-alias-border-l1); background: var(--dsw-alias-bg-base);
  color: var(--dsw-alias-label-primary); font: inherit; line-height: 1.5;
}
.sjs-field textarea { resize: vertical; min-height: 64px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
.sjs-field input:focus, .sjs-field textarea:focus { outline: none; border-color: var(--dsw-alias-brand-primary); }
.sjs-hint { margin: 0; color: var(--dsw-alias-label-secondary); font-size: 12px; line-height: 1.5; }
.sjs-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.sjs-button {
  padding: 6px 14px; border-radius: 6px; border: 1px solid var(--dsw-alias-border-l2);
  background: transparent; color: var(--dsw-alias-label-primary); font: inherit; cursor: pointer;
}
.sjs-button:hover:not(:disabled) { border-color: var(--dsw-alias-brand-primary); }
.sjs-button:disabled { opacity: .55; cursor: default; }
.sjs-button-primary { border-color: var(--dsw-alias-brand-primary); background: var(--dsw-alias-brand-primary); color: #fff; }
.sjs-button-link { border-color: transparent; color: var(--dsw-alias-label-secondary); padding: 6px 4px; }
.sjs-status { font-size: 12px; }
.sjs-status-ok { color: var(--dsw-alias-state-success-primary); }
.sjs-status-error { color: var(--dsw-alias-state-error-primary); }
.sjs-status-warn { color: var(--dsw-alias-state-warn-primary); }
.sjs-probe { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; border-radius: 8px; background: var(--dsw-alias-bg-layer-2); font-size: 12px; line-height: 1.55; }
.sjs-probe code, .sjs-mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; word-break: break-all; }
.sjs-meta { display: grid; grid-template-columns: max-content 1fr; gap: 6px 14px; font-size: 12px; }
.sjs-meta dt { color: var(--dsw-alias-label-secondary); }
.sjs-meta dd { margin: 0; color: var(--dsw-alias-label-primary); word-break: break-all; }
.sjs-pre { margin: 0; padding: 10px 12px; border-radius: 8px; background: var(--dsw-alias-bg-layer-2); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; line-height: 1.55; overflow: auto; max-height: 220px; }
.sjs-empty { margin: 0; color: var(--dsw-alias-label-secondary); }
`

    /**
     * Fetch one API document, turning transport and envelope failures into throws.
     *
     * @param {string} url endpoint.
     * @param {object} [init] fetch options.
     * @returns {Promise<Record<string, unknown>>} parsed JSON body.
     */
    async function callApi(url, init) {
      const response = await fetch(url, init)
      const text = await response.text()
      let body
      try {
        body = text.length > 0 ? JSON.parse(text) : {}
      } catch {
        throw new Error(`unexpected response from ${url}`)
      }
      if (!response.ok || body.ok === false) {
        throw new Error(typeof body.error === 'string' ? body.error : `request failed (${response.status})`)
      }
      return body
    }

    /**
     * Split the textarea into the stored argument list.
     *
     * @param {string} text textarea value.
     * @returns {string[]} trimmed non-empty arguments.
     */
    function splitArgs(text) {
      return String(text ?? '')
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
    }

    /**
     * The settings panel itself.
     *
     * @param {{ t: (key: string) => string, view?: 'summary' | 'page', close?: () => void }} props owner props plus the local translator.
     * @returns {import('react').ReactElement} rendered panel.
     */
    function Panel(props) {
      const t = props.t
      const [state, setState] = React.useState(null)
      const [form, setForm] = React.useState({ python: '', timeoutMs: '120000', extraArgs: '' })
      const [loading, setLoading] = React.useState(true)
      const [busy, setBusy] = React.useState('')
      const [message, setMessage] = React.useState(null)
      const [probe, setProbe] = React.useState(null)
      const [error, setError] = React.useState('')

      const load = React.useCallback(() => {
        setLoading(true)
        setError('')
        callApi(API.state, { headers: { accept: 'application/json' } })
          .then((doc) => {
            setState(doc)
            setForm({
              python: doc.settings?.python ?? '',
              timeoutMs: String(doc.settings?.timeoutMs ?? 120000),
              extraArgs: (doc.settings?.extraArgs ?? []).join('\n'),
            })
            setLoading(false)
          })
          .catch((failure) => {
            setError(failure instanceof Error ? failure.message : String(failure))
            setLoading(false)
          })
      }, [])

      React.useEffect(() => {
        load()
      }, [load])

      const save = () => {
        const timeoutMs = Number(form.timeoutMs)
        if (!Number.isFinite(timeoutMs) || timeoutMs < 1000) {
          setMessage({ kind: 'error', text: t('invalidTimeout') })
          return
        }
        setBusy('save')
        setMessage(null)
        callApi(API.settings, {
          method: 'POST',
          headers: { 'content-type': 'application/json', accept: 'application/json' },
          body: JSON.stringify({
            python: form.python,
            timeoutMs,
            extraArgs: splitArgs(form.extraArgs),
          }),
        })
          .then((doc) => {
            setBusy('')
            setMessage({ kind: 'ok', text: t('saved') })
            if (state) setState({ ...state, settings: doc.settings, settingsPath: doc.settingsPath ?? state.settingsPath })
            if (Array.isArray(doc.settings?.extraArgs)) {
              setForm((current) => ({ ...current, extraArgs: doc.settings.extraArgs.join('\n') }))
            }
          })
          .catch((failure) => {
            setBusy('')
            setMessage({
              kind: 'error',
              text: `${t('saveFailed')}: ${failure instanceof Error ? failure.message : String(failure)}`,
            })
          })
      }

      const runProbe = () => {
        setBusy('probe')
        setProbe(null)
        callApi(API.probe, {
          method: 'POST',
          headers: { 'content-type': 'application/json', accept: 'application/json' },
          body: '{}',
        })
          .then((doc) => {
            setBusy('')
            setProbe(doc)
          })
          .catch((failure) => {
            setBusy('')
            setProbe({ ok: false, error: failure instanceof Error ? failure.message : String(failure) })
          })
      }

      const reset = () => {
        setForm({ python: '', timeoutMs: '120000', extraArgs: '' })
        setMessage(null)
        setProbe(null)
      }

      if (props.view === 'summary') {
        return h('span', { className: 'sjs-hint' }, t('summary'))
      }

      const heading = h('h2', null, t('title'))
      const intro = h('p', { className: 'sjs-intro' }, t('intro'))
      const style = h('style', null, CSS)
      const about = h(
        'section',
        { className: 'sjs-group' },
        h('h3', { className: 'sjs-group-title' }, t('aboutTitle')),
        h('p', { className: 'sjs-positioning' }, t('positioning')),
        h('h4', { className: 'sjs-subtitle' }, t('problemsTitle')),
        h(
          'ul',
          { className: 'sjs-list' },
          ['problem1', 'problem2', 'problem3', 'problem4'].map((key) => h('li', { key }, t(key))),
        ),
        h('h4', { className: 'sjs-subtitle' }, t('fitTitle')),
        h('ul', { className: 'sjs-list' }, h('li', null, t('fitGood')), h('li', null, t('fitBad'))),
        h('h4', { className: 'sjs-subtitle' }, t('usageTitle')),
        h(
          'ol',
          { className: 'sjs-list' },
          ['usage1', 'usage2', 'usage3', 'usage4', 'usage5'].map((key) => h('li', { key }, t(key))),
        ),
        h('p', { className: 'sjs-hint' }, t('note1')),
        h('p', { className: 'sjs-hint' }, t('note2')),
        h(
          'p',
          { className: 'sjs-hint' },
          `${t('learnMore')}：`,
          h(
            'a',
            {
              className: 'sjs-link',
              href: 'https://github.com/FMJ9922/serial-job-session/blob/main/dsh/INTRO.md',
              target: '_blank',
              rel: 'noreferrer',
            },
            t('learnMoreZh'),
          ),
          ' · ',
          h(
            'a',
            {
              className: 'sjs-link',
              href: 'https://github.com/FMJ9922/serial-job-session/blob/main/dsh/INTRO.en.md',
              target: '_blank',
              rel: 'noreferrer',
            },
            t('learnMoreEn'),
          ),
        ),
      )

      if (loading) {
        return h('div', { className: 'sjs-panel' }, style, heading, intro, about, h('p', { className: 'sjs-empty' }, t('loading')))
      }

      if (error) {
        return h(
          'div',
          { className: 'sjs-panel' },
          style,
          heading,
          intro,
          about,
          h('p', { className: 'sjs-status sjs-status-error' }, `${t('loadFailed')}: ${error}`),
          h('div', { className: 'sjs-actions' }, h('button', { type: 'button', className: 'sjs-button', onClick: load }, t('retry'))),
        )
      }

      const settings = state?.settings ?? {}
      const installation = state?.installation
      const installationWarning =
        installation && installation.ok === false
          ? h(
              'p',
              { className: 'sjs-status sjs-status-error' },
              `${t('incompleteTitle')}：${t('incompleteHint')}${(installation.missing ?? []).join('、')}${t('incompleteFix')}`,
            )
          : null
      const metaRows = [
        [t('repo'), state?.repoRoot],
        [t('cli'), state?.cliPath],
        [t('skill'), state?.skill?.name],
        [t('modelInvocation'), state?.skill?.modelInvocable ? t('enabled') : '—'],
        [t('settingsFile'), state?.settingsPath],
        [t('version'), state?.version],
      ].filter((row) => row[1])

      return h(
        'div',
        { className: 'sjs-panel' },
        style,
        heading,
        intro,
        installationWarning,
        about,
        h(
          'section',
          { className: 'sjs-group' },
          h('h3', { className: 'sjs-group-title' }, t('interpreter')),
          h(
            'div',
            { className: 'sjs-field' },
            h('label', { htmlFor: 'sjs-python' }, t('interpreter')),
            h('input', {
              id: 'sjs-python',
              type: 'text',
              spellCheck: false,
              value: form.python,
              placeholder: state?.env?.SJS_PYTHON || t('interpreterPlaceholder'),
              onChange: (event) => setForm({ ...form, python: event.target.value }),
            }),
            h('p', { className: 'sjs-hint' }, t('interpreterHint')),
          ),
          h(
            'div',
            { className: 'sjs-field' },
            h('label', { htmlFor: 'sjs-timeout' }, t('timeout')),
            h('input', {
              id: 'sjs-timeout',
              type: 'number',
              min: 1000,
              max: 600000,
              step: 1000,
              value: form.timeoutMs,
              onChange: (event) => setForm({ ...form, timeoutMs: event.target.value }),
            }),
            h('p', { className: 'sjs-hint' }, t('timeoutHint')),
          ),
          h(
            'div',
            { className: 'sjs-field' },
            h('label', { htmlFor: 'sjs-extra' }, t('extraArgs')),
            h('textarea', {
              id: 'sjs-extra',
              rows: 3,
              spellCheck: false,
              value: form.extraArgs,
              onChange: (event) => setForm({ ...form, extraArgs: event.target.value }),
            }),
            h('p', { className: 'sjs-hint' }, t('extraArgsHint')),
          ),
          h(
            'div',
            { className: 'sjs-actions' },
            h(
              'button',
              {
                type: 'button',
                className: 'sjs-button sjs-button-primary',
                disabled: busy === 'save',
                onClick: save,
              },
              busy === 'save' ? t('saving') : t('save'),
            ),
            h(
              'button',
              {
                type: 'button',
                className: 'sjs-button',
                disabled: busy === 'probe',
                onClick: runProbe,
              },
              busy === 'probe' ? t('probing') : t('probe'),
            ),
            h('button', { type: 'button', className: 'sjs-button sjs-button-link', onClick: reset }, t('reset')),
            message
              ? h(
                  'span',
                  {
                    className:
                      message.kind === 'ok'
                        ? 'sjs-status sjs-status-ok'
                        : 'sjs-status sjs-status-error',
                  },
                  message.text,
                )
              : null,
          ),
          probe
            ? h(
                'div',
                { className: 'sjs-probe' },
                h(
                  'span',
                  { className: probe.ok ? 'sjs-status-ok' : 'sjs-status-error' },
                  probe.ok ? t('probeOk') : t('probeFail'),
                ),
                probe.ok
                  ? h(React.Fragment, null,
                      h('span', null, h('span', { className: 'sjs-mono' }, String(probe.interpreter ?? ''))),
                      h('span', null, h('span', { className: 'sjs-mono' }, String(probe.python ?? ''))),
                    )
                  : h('span', null, String(probe.error ?? '')),
              )
            : null,
          h('p', { className: 'sjs-hint' }, settings.extraArgs?.length
            ? `${t('extraArgs')}: ${settings.extraArgs.join(' ')}`
            : ''),
        ),
        h(
          'section',
          { className: 'sjs-group' },
          h('h3', { className: 'sjs-group-title' }, t('info')),
          h(
            'dl',
            { className: 'sjs-meta' },
            metaRows.flatMap(([label, value]) => [
              h('dt', { key: `${label}-label` }, label),
              h('dd', { key: `${label}-value` }, String(value)),
            ]),
          ),
        ),
        state?.defaults
          ? h(
              'section',
              { className: 'sjs-group' },
              h('h3', { className: 'sjs-group-title' }, t('defaults')),
              h('pre', { className: 'sjs-pre' }, JSON.stringify(state.defaults, null, 2)),
            )
          : null,
      )
    }

    return {
      inject: ['slots'],
      apply(ctx) {
        let translate = (key) => ZH[key] ?? key
        try {
          const locale = ctx.get('locale')
          if (locale && typeof locale.register === 'function' && typeof locale.bind === 'function') {
            locale.register(LOCALE_NS, 'zh', ZH)
            locale.register(LOCALE_NS, 'en', EN)
            const bound = locale.bind(LOCALE_NS)
            translate = (key) => {
              const value = bound(key)
              return typeof value === 'string' && value.length > 0 ? value : ZH[key] ?? key
            }
          }
        } catch (failure) {
          console.error('serial-job-session locale registration failed', failure)
        }

        const PanelView = (props) => h(Panel, { ...props, t: translate })

        ctx.slots.inject('settings.section', () =>
          ctx.slots.register(
            {
              name: 'settings.section',
              id: 'serial-job-session',
              order: 40,
              label: () => translate('sectionLabel'),
            },
            PanelView,
          ),
        )

        ctx.slots.inject('plugins.bundle.config', () =>
          ctx.slots.register(
            {
              name: 'plugins.bundle.config',
              key: 'dsh-serial-job-session',
            },
            PanelView,
          ),
        )
      },
    }
  },
})
