interface OperationsPageHeaderProps {
  eyebrow: string
  title: string
  description: string
  meta: string
}

export function OperationsPageHeader(props: OperationsPageHeaderProps) {
  return <header className="operations-page-header">
    <div><span>{props.eyebrow}</span><h1>{props.title}</h1><p>{props.description}</p></div>
    <strong>{props.meta}</strong>
  </header>
}
