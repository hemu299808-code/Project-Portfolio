import { Link } from 'react-router-dom'
import Shell from '../components/Shell'

export default function NotFound() {
  return <Shell><div className="empty-page"><h1>没找到这次模拟</h1><p>这个链接可能写错了，或者这次运行还没有接入假数据。</p><Link className="primary" to="/runs/pulppal-3">返回模拟总览</Link></div></Shell>
}
