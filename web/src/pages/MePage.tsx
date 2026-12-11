import { Link } from "react-router-dom";
import { useApp } from "../store";
import { Icon, Panel } from "../components/ui";
import { canSwitchServer, switchServer } from "../lib/native";

/** Account page; mainly the "我的" tab on phones (desktop has the user menu in the top bar). */
export default function MePage() {
  const { me, watch, unread, logout } = useApp();
  return (
    <div className="page">
      <Panel flush>
        <div className="me-card">
          <div className="avatar">{me.username.slice(0, 1).toUpperCase()}</div>
          <div>
            <div style={{ fontSize: 17 }}>{me.username}</div>
            <div className="xs muted mono">{me.is_admin ? "管理员" : "受邀用户"} · 自选 {watch.length} 只</div>
          </div>
        </div>
      </Panel>
      <Panel flush>
        <Link to="/watch" className="list-link"><span className="row"><Icon name="star" />自选股</span><Icon name="chevron" size={16} /></Link>
        <Link to="/alerts" className="list-link"><span className="row"><Icon name="bell" />提醒与通知{unread > 0 && <span className="tag" style={{ color: "var(--up)" }}>{unread} 未读</span>}</span><Icon name="chevron" size={16} /></Link>
        {me.is_admin && <Link to="/admin" className="list-link"><span className="row"><Icon name="shield" />管理后台</span><Icon name="chevron" size={16} /></Link>}
        {canSwitchServer() && <button className="list-link" onClick={switchServer}><span className="row"><Icon name="refresh" />切换服务器</span><Icon name="chevron" size={16} /></button>}
        <button className="list-link" onClick={logout} style={{ color: "var(--up)" }}><span className="row"><Icon name="logout" />退出登录</span></button>
      </Panel>
      <p className="disclaimer" style={{ textAlign: "center" }}>数据来自公开渠道，AI 内容仅供参考，不构成投资建议。</p>
    </div>
  );
}
