import type { ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import type { Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { t } from '../../i18n'
import { IconButton } from '../../ui/controls'
import { attempt } from '../../ui/feedback'

const isWebAddress = (address: string | undefined): address is string =>
  /^https?:\/\//i.test(address ?? '')

const textOf = (node: ReactNode): string => {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textOf).join('')
  if (node && typeof node === 'object' && 'props' in node)
    return textOf((node.props as { children?: ReactNode }).children)
  return ''
}

const COMPONENTS: Components = {
  // Links open in the user's browser, never inside Hoolo.
  a: ({ href, children }) =>
    isWebAddress(href) ? (
      <a
        href={href}
        title={href}
        rel="noreferrer"
        onClick={(event) => {
          event.preventDefault()
          void window.hooloDesktop?.openExternalUrl(href)
        }}
      >
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  // A picture from the web would tell its owner that the message was read.
  img: ({ alt }) => <span>{alt}</span>,
  pre: ({ children }) => (
    <div className="code-block">
      <IconButton
        icon="copy"
        label={t('chat.copy_code')}
        onClick={() =>
          void attempt(
            () => navigator.clipboard.writeText(textOf(children).replace(/\n$/, '')),
            t('common.copied'),
          )
        }
      />
      <pre>{children}</pre>
    </div>
  ),
  table: ({ children }) => (
    <div className="table-scroll">
      <table>{children}</table>
    </div>
  ),
}

export function Markdown({ content }: { content: string }) {
  return (
    <div className="markdown-content">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={COMPONENTS}>
        {content}
      </ReactMarkdown>
    </div>
  )
}
