import { useState } from "react";
import { Link } from "react-router-dom";
import { useApp } from "../store";
import { FxToggle, Icon, Panel } from "../components/ui";
import Devices from "../components/Devices";
import ChangePassword from "../components/ChangePassword";
import { canSwitchServer, switchServer } from "../lib/native";

/** Account page: the "我的" tab on phones, and "账号与设备" in the desktop user menu. */
export default function MePage() {
  const { me, watch, unread, logout } = useApp();
  const [pwOpen, setPwOpen] = useState(false);
  const [devKey, setDevKey] = useState(0);
  return (
    <div className="page me-page">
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
        <Link to="/connect-phone" className="list-link"><span className="row"><Icon name="plus" />连接手机</span><Icon name="chevron" size={16} /></Link>
        {me.is_admin && <Link to="/admin" className="list-link"><span className="row"><Icon name="shield" />管理后台</span><Icon name="chevron" size={16} /></Link>}
        {canSwitchServer() && <button className="list-link" onClick={switchServer}><span className="row"><Icon name="refresh" />切换服务器</span><Icon name="chevron" size={16} /></button>}
      </Panel>
      <Panel title="登录设备" en="DEVICES">
        <Devices reloadKey={devKey} />
      </Panel>
      <Panel title="修改密码" en="PASSWORD"
        extra={<button className="ghost" onClick={() => setPwOpen(!pwOpen)} aria-expanded={pwOpen}>{pwOpen ? "收起" : "展开"}</button>}>
        {pwOpen
          ? <ChangePassword onDone={() => setDevKey((k) => k + 1)} />
          : <div className="small muted">改密码后，除本机以外的设备都会退出登录。</div>}
      </Panel>
      <Panel title="显示" en="DISPLAY">
        <FxToggle />
      </Panel>
      <Panel flush>
        <button className="list-link" onClick={logout} style={{ color: "var(--danger)" }}><span className="row"><Icon name="logout" />退出登录</span></button>
      </Panel>
      <p className="disclaimer" style={{ textAlign: "center" }}>数据来自公开渠道，AI 内容仅供参考，不构成投资建议。</p>
    </div>
  );
}
