// Monaco is bundled locally (no CDN) with only the core editor worker and
// tokenisers for the languages generated projects use.
import { loader } from '@monaco-editor/react'
import * as monaco from 'monaco-editor/editor/editor.api'
import * as pythonLang from 'monaco-editor/languages/definitions/python/python'
import * as markdownLang from 'monaco-editor/languages/definitions/markdown/markdown'
import * as iniLang from 'monaco-editor/languages/definitions/ini/ini'
import * as yamlLang from 'monaco-editor/languages/definitions/yaml/yaml'
import * as javascriptLang from 'monaco-editor/languages/definitions/javascript/javascript'
import * as typescriptLang from 'monaco-editor/languages/definitions/typescript/typescript'
import * as htmlLang from 'monaco-editor/languages/definitions/html/html'
import * as cssLang from 'monaco-editor/languages/definitions/css/css'
import * as sqlLang from 'monaco-editor/languages/definitions/sql/sql'
import * as shellLang from 'monaco-editor/languages/definitions/shell/shell'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'

// Register Monarch tokenisers eagerly (they are small) so highlighting never
// depends on a lazy chunk being fetched after the editor mounts.
const LANGUAGES: Record<string, { conf: unknown; language: unknown }> = {
  python: pythonLang,
  markdown: markdownLang,
  ini: iniLang,
  yaml: yamlLang,
  javascript: javascriptLang,
  typescript: typescriptLang,
  html: htmlLang,
  css: cssLang,
  sql: sqlLang,
  shell: shellLang,
}
for (const [id, def] of Object.entries(LANGUAGES)) {
  monaco.languages.register({ id })
  monaco.languages.setMonarchTokensProvider(id, def.language as monaco.languages.IMonarchLanguage)
  monaco.languages.setLanguageConfiguration(id, def.conf as monaco.languages.LanguageConfiguration)
}

self.MonacoEnvironment = {
  getWorker: () => new EditorWorker(),
}

monaco.editor.defineTheme('relay-paper', {
  base: 'vs',
  inherit: true,
  rules: [
    { token: 'comment', foreground: '7D8AA0', fontStyle: 'italic' },
    { token: 'keyword', foreground: '2B55D6' },
    { token: 'string', foreground: '0E8466' },
    { token: 'number', foreground: 'A86B0F' },
    { token: 'type', foreground: '9B3A6E' },
    { token: 'identifier', foreground: '15233B' },
    { token: 'delimiter', foreground: '4A5A72' },
  ],
  colors: {
    'editor.background': '#F8F9FB',
    'editor.foreground': '#15233B',
    'editorLineNumber.foreground': '#B9C2CF',
    'editorLineNumber.activeForeground': '#4A5A72',
    'editor.lineHighlightBackground': '#EEF1F5',
    'editor.selectionBackground': '#E3E9FB',
    'editorIndentGuide.background1': '#E4E8EE',
    'diffEditor.insertedTextBackground': '#0E846622',
    'diffEditor.removedTextBackground': '#C2372E22',
    'diffEditor.insertedLineBackground': '#DCF1EA80',
    'diffEditor.removedLineBackground': '#F8E2E080',
  },
})

loader.config({ monaco })

export const EDITOR_OPTIONS = {
  readOnly: true,
  domReadOnly: true,
  minimap: { enabled: false },
  fontFamily: '"JetBrains Mono Variable", ui-monospace, monospace',
  fontSize: 13,
  lineHeight: 20,
  scrollBeyondLastLine: false,
  renderLineHighlight: 'line' as const,
  padding: { top: 12, bottom: 12 },
  automaticLayout: true,
}
