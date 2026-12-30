import { routeStore } from './core/route'
import { ToolApprovalDialog } from './features/approvals/ToolDialogs'
import { ToastCenter } from './ui/ToastCenter'
import { Tooltips } from './ui/Tooltips'
import { MainWindow, SmallWindow } from './windows'

export function App() {
  const { page } = routeStore.get()
  return (
    <>
      {page === 'quick' || page === 'pet' ? <SmallWindow kind={page} /> : <MainWindow />}
      {page !== 'pet' && <ToolApprovalDialog />}
      <ToastCenter />
      <Tooltips />
    </>
  )
}
