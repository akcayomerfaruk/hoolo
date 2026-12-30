import { t } from '../../i18n'

/** Three dots while Hoolo is working on an answer. */
export const Thinking = () => (
  <div className="thinking" role="status" aria-label={t('chat.thinking')}>
    <i />
    <i />
    <i />
  </div>
)
