import { DiffEditor, Editor } from '@monaco-editor/react'
import { useEffect, useMemo, useState } from 'react'
import { useResource } from '../hooks/useResource'
import { formatBytes, timeAgo } from '../lib/format'
import { api } from '../services/api'
import { EDITOR_OPTIONS } from '../services/monaco'
import type { FileView, RevisionView } from '../types/api'
import { Empty, ErrorNotice, Loading } from './primitives'

type Selection = { group: 'source' | 'tests'; path: string }

export function CodeView({ workflowId, refreshKey }: { workflowId: string; refreshKey: unknown }) {
  const { data, error, loading } = useResource(() => api.code(workflowId), [workflowId, refreshKey])
  const [revisionIndex, setRevisionIndex] = useState<number | 'latest'>('latest')
  const [selection, setSelection] = useState<Selection>()
  const [compare, setCompare] = useState(false)

  const revisions = data?.revisions ?? []
  const revision: RevisionView | undefined =
    revisionIndex === 'latest' ? revisions[revisions.length - 1] : revisions[revisionIndex]
  const previous = revision ? revisions[revision.index - 1] : undefined
  const sourceFiles = revisionIndex === 'latest' ? data?.files ?? [] : revision?.files ?? []
  const testFiles = data?.test_files ?? []

  useEffect(() => {
    if (selection && [...sourceFiles, ...testFiles].some((f) => f.path === selection.path)) return
    const first = revision?.changed[0] ?? sourceFiles[0]?.path
    if (first) setSelection({ group: 'source', path: first })
  }, [sourceFiles, testFiles, selection, revision])

  const files = selection?.group === 'tests' ? testFiles : sourceFiles
  const current = files.find((f) => f.path === selection?.path)
  const before = previous?.files.find((f) => f.path === selection?.path)

  if (error) return <ErrorNotice error={error} />
  if (!data && loading) return <Loading label="Loading code" />
  if (!data || (sourceFiles.length === 0 && testFiles.length === 0))
    return <Empty title="No code yet">The Developer writes files after the plan is ready.</Empty>

  const canCompare = selection?.group === 'source' && !!previous

  return (
    <div className="grid gap-4 lg:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className="space-y-5">
        <label className="block text-sm">
          <span className="text-ink-soft">Revision</span>
          <select
            className="field mt-1"
            value={revisionIndex}
            onChange={(e) => {
              setRevisionIndex(e.target.value === 'latest' ? 'latest' : Number(e.target.value))
              setCompare(false)
            }}
          >
            <option value="latest">Latest</option>
            {revisions.map((r) => (
              <option key={r.index} value={r.index}>
                {r.iteration === 0 ? 'First attempt' : `Correction ${r.iteration}`} ({r.changed.length} changed)
              </option>
            ))}
          </select>
        </label>
        {revision && (
          <p className="text-sm text-ink-soft">
            {revision.summary}
            <span className="mt-1 block text-xs text-ink-faint">Developer, {timeAgo(revision.timestamp)}</span>
          </p>
        )}
        <FileTree
          title="Source"
          files={sourceFiles}
          changed={revision?.changed ?? []}
          selected={selection?.group === 'source' ? selection.path : undefined}
          onSelect={(path) => setSelection({ group: 'source', path })}
        />
        <FileTree
          title="Tests (written by the Tester)"
          files={testFiles}
          changed={[]}
          selected={selection?.group === 'tests' ? selection.path : undefined}
          onSelect={(path) => {
            setSelection({ group: 'tests', path })
            setCompare(false)
          }}
        />
      </aside>

      <div className="sheet min-w-0 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule px-4 py-2">
          <code className="code-text truncate text-ink">{current?.path ?? 'No file selected'}</code>
          <div className="flex items-center gap-4 text-sm">
            {current && <span className="text-ink-faint">{formatBytes(current.size)}</span>}
            <label className={`flex items-center gap-2 ${canCompare ? '' : 'opacity-40'}`}>
              <input
                type="checkbox"
                checked={compare && canCompare}
                disabled={!canCompare}
                onChange={(e) => setCompare(e.target.checked)}
              />
              Compare with previous revision
            </label>
          </div>
        </div>
        <div className="h-[34rem]">
          {current &&
            (compare && canCompare ? (
              <DiffEditor
                original={before?.content ?? ''}
                modified={current.content}
                language={current.language}
                theme="relay-paper"
                options={{ ...EDITOR_OPTIONS, renderSideBySide: true }}
              />
            ) : (
              <Editor
                path={`${selection?.group}/${current.path}`}
                value={current.content}
                language={current.language}
                theme="relay-paper"
                options={EDITOR_OPTIONS}
              />
            ))}
        </div>
      </div>
    </div>
  )
}

interface TreeNode {
  name: string
  path?: string
  children: Map<string, TreeNode>
}

function buildTree(files: FileView[]): TreeNode {
  const root: TreeNode = { name: '', children: new Map() }
  for (const file of files) {
    const parts = file.path.split('/')
    let node = root
    parts.forEach((part, i) => {
      if (!node.children.has(part)) node.children.set(part, { name: part, children: new Map() })
      node = node.children.get(part)!
      if (i === parts.length - 1) node.path = file.path
    })
  }
  return root
}

function FileTree({
  title,
  files,
  changed,
  selected,
  onSelect,
}: {
  title: string
  files: FileView[]
  changed: string[]
  selected?: string
  onSelect: (path: string) => void
}) {
  const tree = useMemo(() => buildTree(files), [files])
  if (!files.length) return null
  return (
    <nav aria-label={title}>
      <p className="mb-1 text-sm text-ink-soft">{title}</p>
      <ul className="code-text">
        <TreeLevel node={tree} depth={0} changed={changed} selected={selected} onSelect={onSelect} />
      </ul>
    </nav>
  )
}

function TreeLevel({
  node,
  depth,
  changed,
  selected,
  onSelect,
}: {
  node: TreeNode
  depth: number
  changed: string[]
  selected?: string
  onSelect: (path: string) => void
}) {
  const entries = [...node.children.values()].sort((a, b) => {
    const aDir = a.children.size > 0 && !a.path
    const bDir = b.children.size > 0 && !b.path
    return aDir === bDir ? a.name.localeCompare(b.name) : aDir ? -1 : 1
  })
  return (
    <>
      {entries.map((child) =>
        child.path ? (
          <li key={child.path}>
            <button
              type="button"
              onClick={() => onSelect(child.path!)}
              aria-current={selected === child.path ? 'true' : undefined}
              className={`flex w-full items-center justify-between rounded px-2 py-1 text-left ${
                selected === child.path ? 'bg-ink text-sheet' : 'hover:bg-rule/50'
              }`}
              style={{ paddingLeft: `${0.5 + depth * 0.9}rem` }}
            >
              <span className="truncate">{child.name}</span>
              {changed.includes(child.path) && (
                <span
                  className="ml-2 size-1.5 shrink-0 rounded-full"
                  style={{ background: 'var(--color-developer)' }}
                  title="Changed in this revision"
                />
              )}
            </button>
          </li>
        ) : (
          <li key={child.name}>
            <p className="px-2 py-1 text-ink-faint" style={{ paddingLeft: `${0.5 + depth * 0.9}rem` }}>
              {child.name}/
            </p>
            <ul>
              <TreeLevel node={child} depth={depth + 1} changed={changed} selected={selected} onSelect={onSelect} />
            </ul>
          </li>
        ),
      )}
    </>
  )
}
