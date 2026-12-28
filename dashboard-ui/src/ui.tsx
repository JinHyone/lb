import type { ReactNode } from 'react'
import { AlertCircle, LoaderCircle, Inbox, type LucideIcon } from 'lucide-react'

export function Panel({ title, subtitle, action, children, className = '' }: {
  title?: string; subtitle?: string; action?: ReactNode; children: ReactNode; className?: string
}) {
  return <section className={'panel ' + className}>
    {title && <div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>}
    {children}
  </section>
}
export function Loading() {
  return <div className="state" role="status"><LoaderCircle className="spin" size={20}/> 불러오는 중</div>
}
export function ErrorState({ message }: { message: string }) {
  return <div className="state error" role="alert"><AlertCircle size={18}/>{message}</div>
}
export function Empty({ children = '기록이 없습니다.' }: { children?: ReactNode }) {
  return <div className="state"><Inbox size={20}/>{children}</div>
}
export function Metric({ label, value, icon: Icon, tone = 'teal', caption }: {
  label: string; value: string; icon: LucideIcon; tone?: string; caption?: string
}) {
  return <div className="metric"><div className={'metric-icon ' + tone}><Icon size={20}/></div>
    <div className="metric-label">{label}</div><div className="metric-value">{value}</div>
    {caption && <div className="metric-caption">{caption}</div>}</div>
}
export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>
}
export function Notice({ text }: { text: string }) {
  return text ? <p className="notice" role="status">{text}</p> : null
}
