export default function Emphasis({ text, strong }: { text: string; strong: string }) {
  const [before, ...rest] = text.split(strong)
  return <>{before}<strong>{strong}</strong>{rest.join(strong)}</>
}
