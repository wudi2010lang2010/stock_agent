import { useState, useEffect, useRef } from 'react'
import './App.css'

const API_BASE = 'http://127.0.0.1:8000/api/v1';

function App() {
  const [activeTab, setActiveTab] = useState('workbench');
  
  // 系统设置状态
  const [token, setToken] = useState('');
  const [qpm, setQpm] = useState(60);
  const [notification, setNotification] = useState(0);
  const [isTestingToken, setIsTestingToken] = useState(false);
  const [isSavingSettings, setIsSavingSettings] = useState(false);
  
  // 盘前筛选状态
  const [tradeDate, setTradeDate] = useState(() => {
    const today = new Date();
    const yyyy = today.getFullYear();
    const mm = String(today.getMonth() + 1).padStart(2, '0');
    const dd = String(today.getDate()).padStart(2, '0');
    return `${yyyy}${mm}${dd}`;
  });
  const [isRunning, setIsRunning] = useState(false);
  const [taskId, setTaskId] = useState(null);
  const [progress, setProgress] = useState(0);
  const [logs, setLogs] = useState('');
  const [results, setResults] = useState([]);
  const [taskStatus, setTaskStatus] = useState('');
  
  // 交易账本状态
  const [buyPlans, setBuyPlans] = useState([]);
  const [positions, setPositions] = useState([]);
  
  // 弹窗状态
  const [showBuyDialog, setShowBuyDialog] = useState(false);
  const [selectedPlanForBuy, setSelectedPlanForBuy] = useState(null);
  const [buyPrice, setBuyPrice] = useState('');
  const [buyQty, setBuyQty] = useState('');
  const [buyDate, setBuyDate] = useState('');
  const [isConfirmingBuy, setIsConfirmingBuy] = useState(false);
  
  const [showSellDialog, setShowSellDialog] = useState(false);
  const [selectedPosForSell, setSelectedPosForSell] = useState(null);
  const [sellPrice, setSellPrice] = useState('');
  const [sellQty, setSellQty] = useState('');
  const [sellDate, setSellDate] = useState('');
  const [isConfirmingSell, setIsConfirmingSell] = useState(false);
  
  // 自定义 Toast 通知
  const [toasts, setToasts] = useState([]);
  
  // 备选池强制提升计划 Dialog
  const [showUpgradeDialog, setShowUpgradeDialog] = useState(false);
  const [selectedStockForUpgrade, setSelectedStockForUpgrade] = useState(null);
  const [upgradeReason, setUpgradeReason] = useState('');
  
  // 数据同步状态
  const [syncProgress, setSyncProgress] = useState(0);
  const [syncStatus, setSyncStatus] = useState('pending');
  const [lastSyncDate, setLastSyncDate] = useState('20260101');
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncTaskId, setSyncTaskId] = useState(null);
  const [syncLogs, setSyncLogs] = useState('');
  
  const logTerminalRef = useRef(null);
  const syncLogTerminalRef = useRef(null);
  const pollerRef = useRef(null);
  const syncPollerRef = useRef(null);
  
  // 回测与策略记忆状态
  const [backtestTimeFrame, setBacktestTimeFrame] = useState('all');
  const [backtestStats, setBacktestStats] = useState(null);
  const [isRecomputingBacktest, setIsRecomputingBacktest] = useState(false);

  // 播放清脆的警报声音 (使用 Web Audio API，无需静态资源)
  const playAlertSound = () => {
    try {
      const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      const oscillator = audioCtx.createOscillator();
      const gainNode = audioCtx.createGain();
      oscillator.connect(gainNode);
      gainNode.connect(audioCtx.destination);
      
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(880, audioCtx.currentTime); // 880Hz 音高
      gainNode.gain.setValueAtTime(0.1, audioCtx.currentTime); // 0.1 音量
      
      oscillator.start();
      oscillator.stop(audioCtx.currentTime + 0.3); // 持续 0.3 秒
    } catch (e) { console.error(e);
      console.warn('播放警报声失败:', e);
    }
  };

  // 添加通知
  const addToast = (type, message) => {
    const id = Date.now() + Math.random().toString(36).substr(2, 5);
    setToasts((prev) => [...prev, { id, type, message }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  };

  // 1. 初始化时获取系统配置、买入计划、持仓列表、盘前预测结果
  useEffect(() => {
    fetchSettings();
    fetchBuyPlans();
    fetchPositions();
    fetchPremarketResults(tradeDate);
    fetchSyncStatus();
    
    return () => {
      if (pollerRef.current) clearInterval(pollerRef.current);
      if (syncPollerRef.current) clearInterval(syncPollerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 警报高频轮询与盘中价格刷新 (警报 5 秒，持仓 10 秒)
  useEffect(() => {
    async function fetchUnreadAlerts() {
      try {
        const res = await fetch(`${API_BASE}/trading/alerts?unread_only=true`);
        if (res.ok) {
          const data = await res.json();
          if (data && data.length > 0) {
            playAlertSound();
            data.forEach((alert) => {
              addToast('error', alert.message);
            });
            // 立即标记为已读
            const alertIds = data.map((alert) => alert.alert_id);
            await fetch(`${API_BASE}/trading/alerts/mark-read`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ alert_ids: alertIds })
            });
          }
        }
      } catch (e) { console.error(e);
        console.error('获取未读警报失败:', e);
      }
    };

    const alertInterval = setInterval(fetchUnreadAlerts, 5000);
    const positionInterval = setInterval(fetchPositions, 10000);

    // 首次加载立即执行一次
    fetchUnreadAlerts();

    return () => {
      clearInterval(alertInterval);
      clearInterval(positionInterval);
    };
  }, []);

  // 监听日志追加，自动滚动到底部
  useEffect(() => {
    if (logTerminalRef.current) {
      logTerminalRef.current.scrollTop = logTerminalRef.current.scrollHeight;
    }
  }, [logs]);

  // 监听同步日志追加，自动滚动到底部
  useEffect(() => {
    if (syncLogTerminalRef.current) {
      syncLogTerminalRef.current.scrollTop = syncLogTerminalRef.current.scrollHeight;
    }
  }, [syncLogs]);

  // 拉取设置
  async function fetchSettings() {
    try {
      const res = await fetch(`${API_BASE}/settings`);
      if (res.ok) {
        const data = await res.json();
        setToken(data.tushare_token || '');
        setQpm(data.qpm_limit || 60);
        setNotification(data.windows_notification_enabled || 0);
      }
    } catch (e) { console.error(e);
      addToast('error', '获取系统设置失败，请检查后端 API');
    }
  };

  // 保存设置
  const handleSaveSettings = async () => {
    setIsSavingSettings(true);
    try {
      const res = await fetch(`${API_BASE}/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          tushare_token: token,
          qpm_limit: qpm,
          windows_notification_enabled: notification
        })
      });
      if (res.ok) {
        addToast('success', '配置保存成功！');
      } else {
        addToast('error', '配置保存失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '连接服务器失败');
    } finally {
      setIsSavingSettings(false);
    }
  };

  // 获取历史行情同步状态
  async function fetchSyncStatus() {
    try {
      const res = await fetch(`${API_BASE}/sync/status`);
      if (res.ok) {
        const data = await res.json();
        setSyncStatus(data.status || 'pending');
        setLastSyncDate(data.last_sync_date || '20260101');
      }
    } catch (e) { console.error(e);
      console.error(e);
    }
  };

  // 测试 Tushare Token 连通性
  const handleTestToken = async () => {
    if (!token) {
      addToast('error', '请先填写 Token 才能进行校验');
      return;
    }
    setIsTestingToken(true);
    try {
      const res = await fetch(`${API_BASE}/sync/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: token })
      });
      if (res.ok) {
        const data = await res.json();
        addToast('success', data.message || 'Tushare 接口测试连通正常！');
      } else {
        const err = await res.json();
        addToast('error', err.detail || 'Token 格式校验未通过，请检查');
      }
    } catch (e) { console.error(e);
      addToast('error', '连接后端超时，请检查服务是否开启');
    } finally {
      setIsTestingToken(false);
    }
  };

  // 启动增量数据同步
  const handleRunSync = async () => {
    if (isSyncing) return;
    setIsSyncing(true);
    setSyncProgress(0);
    setSyncLogs('');
    setSyncStatus('running');
    
    try {
      const res = await fetch(`${API_BASE}/sync/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({})
      });
      if (res.ok) {
        const data = await res.json();
        setSyncTaskId(data.task_id);
        addToast('success', '增量数据同步任务已异步启动，正在后台拉取交易日切片...');
        startSyncPoller(data.task_id);
      } else {
        const err = await res.json();
        addToast('error', err.detail || '启动增量同步失败');
        setIsSyncing(false);
        setSyncStatus('failed');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络连接异常，无法拉起同步任务');
      setIsSyncing(false);
      setSyncStatus('failed');
    }
  };

  // 轮询增量数据同步进度
  const startSyncPoller = (tid) => {
    if (syncPollerRef.current) clearInterval(syncPollerRef.current);
    
    syncPollerRef.current = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/tasks/${tid}`);
        if (res.ok) {
          const data = await res.json();
          setSyncProgress(data.progress);
          setSyncLogs(data.logs || '');
          setSyncStatus(data.status);
          
          if (data.status === 'success') {
            clearInterval(syncPollerRef.current);
            setIsSyncing(false);
            addToast('success', '✨ 历史行情及指标增量同步全部完成！');
            fetchSyncStatus();
          } else if (['failed', 'cancelled', 'interrupted'].includes(data.status)) {
            clearInterval(syncPollerRef.current);
            setIsSyncing(false);
            addToast('error', `同步已终止。原因: ${data.error_message || '未知'}`);
            fetchSyncStatus();
          }
        }
      } catch (e) { console.error(e);
        console.error('同步状态轮询出错:', e);
      }
    }, 1500);
  };

  // 暂停同步任务
  const handleCancelSync = async () => {
    if (!syncTaskId) return;
    try {
      const res = await fetch(`${API_BASE}/tasks/${syncTaskId}/cancel`, { method: 'POST' });
      if (res.ok) {
        addToast('warn', '已发送数据同步暂停指令，等待后台任务安全退场...');
      }
    } catch (e) { console.error(e);
      addToast('error', '操作暂停失败');
    }
  };

  // 拉取回测与策略记忆统计
  async function fetchBacktestStats(tf = 30) {
    try {
      const res = await fetch(`${API_BASE}/backtest/statistics?time_frame=${tf}`);
      if (res.ok) {
        const data = await res.json();
        setBacktestStats(data);
      }
    } catch (e) { console.error(e);
      console.error('获取策略记忆统计失败:', e);
    }
  };

  // 手动触发策略记忆收益率前向重算
  const handleRecomputeBacktest = async () => {
    if (isRecomputingBacktest) return;
    setIsRecomputingBacktest(true);
    addToast('success', '策略前向收益重算任务已启动，正在 DuckDB 引擎中极速更新...');
    try {
      const res = await fetch(`${API_BASE}/backtest/recompute`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        addToast('success', `✨ 策略记忆重算成功！共处理并更新了 ${data.processed} 条记录。`);
        fetchBacktestStats();
      } else {
        const err = await res.json();
        addToast('error', err.detail || '重算失败，行情数据库忙或写锁冲突');
      }
    } catch (e) { console.error(e);
      addToast('error', '连接后端超时，请检查服务是否开启');
    } finally {
      setIsRecomputingBacktest(false);
    }
  };

  // 监听 Tab 切换到回测面板，自动拉取数据
  useEffect(() => {
    if (activeTab === 'backtest') {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchBacktestStats(backtestTimeFrame);
    }
  }, [activeTab, backtestTimeFrame]);

  // 拉取买入计划
  async function fetchBuyPlans() {
    try {
      const res = await fetch(`${API_BASE}/trading/plans`);
      if (res.ok) {
        const data = await res.json();
        setBuyPlans(data);
      }
    } catch (e) { console.error(e);
      console.error(e);
    }
  };

  // 拉取持仓列表
  async function fetchPositions() {
    try {
      const res = await fetch(`${API_BASE}/trading/positions`);
      if (res.ok) {
        const data = await res.json();
        setPositions(data);
      }
    } catch (e) { console.error(e);
      console.error(e);
    }
  };

  // 拉取盘前预测结果
  async function fetchPremarketResults(date) {
    try {
      const res = await fetch(`${API_BASE}/premarket/results?trade_date=${date}`);
      if (res.ok) {
        const data = await res.json();
        setResults(data.results || []);
      }
    } catch (e) { console.error(e);
      console.error(e);
    }
  };

  // 拉起盘前筛选后台任务
  const handleRunPremarket = async () => {
    if (isRunning) return;
    setIsRunning(true);
    setProgress(0);
    setLogs('');
    setTaskStatus('running');
    
    try {
      const res = await fetch(`${API_BASE}/premarket/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ trade_date: tradeDate })
      });
      
      if (res.ok) {
        const data = await res.json();
        setTaskId(data.task_id);
        addToast('success', '盘前筛选任务已成功拉起，正在后台并发计算...');
        startTaskPoller(data.task_id);
      } else {
        const err = await res.json();
        addToast('error', err.detail || '启动盘前筛选失败');
        setIsRunning(false);
        setTaskStatus('failed');
      }
    } catch (e) { console.error(e);
      addToast('error', '无法连接到后端 Web 服务，请检查服务是否运行。');
      setIsRunning(false);
      setTaskStatus('failed');
    }
  };

  // 中断/取消任务
  const handleCancelTask = async () => {
    if (!taskId) return;
    try {
      const res = await fetch(`${API_BASE}/tasks/${taskId}/cancel`, { method: 'POST' });
      if (res.ok) {
        addToast('warn', '已发送取消指令，等待后台任务优雅退场...');
      }
    } catch (e) { console.error(e);
      addToast('error', '操作失败');
    }
  };

  // 轮询任务状态
  const startTaskPoller = (tid) => {
    if (pollerRef.current) clearInterval(pollerRef.current);
    
    pollerRef.current = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/tasks/${tid}`);
        if (res.ok) {
          const data = await res.json();
          setProgress(data.progress);
          setLogs(data.logs || '');
          setTaskStatus(data.status);
          
          if (data.status === 'success') {
            clearInterval(pollerRef.current);
            setIsRunning(false);
            addToast('success', '✨ 盘前筛选全部计算完成，Top20 快照已成功存盘！');
            fetchPremarketResults(tradeDate);
          } else if (['failed', 'cancelled', 'interrupted'].includes(data.status)) {
            clearInterval(pollerRef.current);
            setIsRunning(false);
            addToast('error', `任务终止。状态: ${data.status}，原因: ${data.error_message || '未知'}`);
          }
        }
      } catch (e) { console.error(e);
        console.error(e);
      }
    }, 1500);
  };

  // 智能克隆到买入计划
  const handleCloneToPlan = async (stock) => {
    if (stock.candidate_bucket === 'watch_11_20') {
      addToast('error', '安全拦截：观察池（Top11-20）个股禁止交易克隆！');
      return;
    }
    if (stock.candidate_bucket === 'backup_4_10') {
      setSelectedStockForUpgrade(stock);
      setUpgradeReason('');
      setShowUpgradeDialog(true);
      return;
    }
    
    if (!stock.reference_price) {
      addToast('error', '该个股缺少有效的盘后基准参考价，无法创建真实买入计划。');
      return;
    }
    
    // 对于 core_1_3 (Top1-3)
    try {
      const res = await fetch(`${API_BASE}/trading/plans`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: stock.code,
          name: stock.name,
          price: stock.reference_price, // 强制使用参考价
          quantity: 100, // 初始 1 手
          source: 'top5',
          notes: `由盘前核心池条件化交易计划智能克隆。题材: ${stock.theme || '无'}`
        })
      });
      
      if (res.ok) {
        addToast('success', `个股 [${stock.name}] 已克隆到买入计划列表中！`);
        fetchBuyPlans();
      } else {
        addToast('error', '克隆失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    }
  };

  // 确认备选池提升计划
  const handleConfirmUpgrade = async () => {
    if (!upgradeReason || upgradeReason.trim().length < 10) {
      addToast('error', '提升为计划必须填写强制提升原由，且不少于 10 个字。');
      return;
    }
    if (!selectedStockForUpgrade?.reference_price) {
      addToast('error', '该备选个股缺少有效的盘后基准参考价，无法强制提升。');
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/trading/plans`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          code: selectedStockForUpgrade.code,
          name: selectedStockForUpgrade.name,
          price: selectedStockForUpgrade.reference_price,
          quantity: 100,
          source: 'upgrade_backup',
          upgrade_reason: upgradeReason,
          notes: `由盘前备选池强制提升为买入计划。题材: ${selectedStockForUpgrade.theme || '无'}。原由: ${upgradeReason}`
        })
      });
      if (res.ok) {
        addToast('success', `个股 [${selectedStockForUpgrade.name}] 已提升为买入计划！`);
        setShowUpgradeDialog(false);
        fetchBuyPlans();
      } else {
        const err = await res.json();
        addToast('error', err.detail || '提升失败');
      }
    } catch(e) { console.error(e);
      addToast('error', '网络异常');
    }
  };

  // 取消买入计划
  const handleCancelPlan = async (planId) => {
    try {
      const res = await fetch(`${API_BASE}/trading/plans/${planId}/cancel`, { method: 'POST' });
      if (res.ok) {
        addToast('success', '计划已取消');
        fetchBuyPlans();
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    }
  };

  // 弹出买入确认 Dialog
  const openBuyDialog = (plan) => {
    setSelectedPlanForBuy(plan);
    setBuyPrice(plan.price);
    setBuyQty(plan.quantity);
    const now = new Date();
    const nowStr = now.getFullYear() + '-' + 
      String(now.getMonth() + 1).padStart(2, '0') + '-' + 
      String(now.getDate()).padStart(2, '0') + ' ' + 
      String(now.getHours()).padStart(2, '0') + ':' + 
      String(now.getMinutes()).padStart(2, '0') + ':' + 
      String(now.getSeconds()).padStart(2, '0');
    setBuyDate(nowStr);
    setShowBuyDialog(true);
  };

  // 确认成交买入
  const handleConfirmBuy = async () => {
    if (!buyPrice || !buyQty) {
      addToast('error', '请填写价格和数量');
      return;
    }
    setIsConfirmingBuy(true);
    try {
      const res = await fetch(`${API_BASE}/trading/confirm_buy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          plan_id: selectedPlanForBuy?.plan_id || null,
          code: selectedPlanForBuy.code,
          name: selectedPlanForBuy.name,
          price: parseFloat(buyPrice),
          quantity: parseInt(buyQty),
          trade_time: buyDate
        })
      });
      
      if (res.ok) {
        const data = await res.json();
        addToast('success', `买入成交确认成功！${data.message}`);
        setShowBuyDialog(false);
        fetchBuyPlans();
        fetchPositions();
      } else {
        addToast('error', '成交录入失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    } finally {
      setIsConfirmingBuy(false);
    }
  };

  // 弹出平仓卖出 Dialog
  const openSellDialog = (pos) => {
    setSelectedPosForSell(pos);
    setSellPrice(pos.current_price || pos.cost_price);
    setSellQty(pos.available_quantity);
    const now = new Date();
    const nowStr = now.getFullYear() + '-' + 
      String(now.getMonth() + 1).padStart(2, '0') + '-' + 
      String(now.getDate()).padStart(2, '0') + ' ' + 
      String(now.getHours()).padStart(2, '0') + ':' + 
      String(now.getMinutes()).padStart(2, '0') + ':' + 
      String(now.getSeconds()).padStart(2, '0');
    setSellDate(nowStr);
    setShowSellDialog(true);
  };

  // 确认平仓卖出
  const handleConfirmSell = async () => {
    if (!sellPrice || !sellQty) {
      addToast('error', '请填写卖出价格和数量');
      return;
    }
    setIsConfirmingSell(true);
    try {
      const res = await fetch(`${API_BASE}/trading/positions/${selectedPosForSell.position_id}/sell`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          price: parseFloat(sellPrice),
          quantity: parseInt(sellQty),
          trade_time: sellDate
        })
      });
      
      if (res.ok) {
        const data = await res.json();
        addToast('success', `平仓卖出确认成功！本次实现盈亏: ${data.realized_pnl.toFixed(2)} 元`);
        setShowSellDialog(false);
        fetchPositions();
      } else {
        const err = await res.json();
        addToast('error', err.detail || '平仓操作失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    } finally {
      setIsConfirmingSell(false);
    }
  };

  return (
    <div className="app-container">
      {/* 头部状态 */}
      <header>
        <div className="brand-section">
          <div className="brand-logo">🌌 Hot Stock Agent Web</div>
          <span style={{ fontSize: '13px', color: 'var(--text-dark)' }}>MVP v3.1</span>
        </div>
        <div className="system-status">
          <div className="status-badge">
            <span className="status-dot green"></span>
            <span>API 连通</span>
          </div>
          <div className="status-badge">
            <span>行情库: </span>
            <span style={{ color: 'var(--gold-primary)', fontWeight: 'bold' }}>Web 互斥写锁定</span>
          </div>
        </div>
      </header>

      {/* 导航标签 */}
      <div className="tabs-navigation">
        <button 
          className={`tab-btn ${activeTab === 'workbench' ? 'active' : ''}`}
          onClick={() => setActiveTab('workbench')}
        >
          📈 今日工作台
        </button>
        <button 
          className={`tab-btn ${activeTab === 'ledger' ? 'active' : ''}`}
          onClick={() => setActiveTab('ledger')}
        >
          💼 交易账本与持仓
        </button>
        <button 
          className={`tab-btn ${activeTab === 'backtest' ? 'active' : ''}`}
          onClick={() => setActiveTab('backtest')}
        >
          🔬 策略记忆回测
        </button>
        <button 
          className={`tab-btn ${activeTab === 'settings' ? 'active' : ''}`}
          onClick={() => setActiveTab('settings')}
        >
          ⚙️ 系统设置与数据同步
        </button>
      </div>

      {/* Tab 1: 今日工作台与盘前筛选 */}
      {activeTab === 'workbench' && (
        <div className="glass-panel">
          <h2>📊 盘前主线筛选与 Top5 今日策略</h2>
          
          <div className="actions-bar">
            <div className="input-group">
              <span className="input-label">预测基准日期</span>
              <input 
                type="text" 
                className="glow-input" 
                value={tradeDate}
                onChange={(e) => setTradeDate(e.target.value)}
                placeholder="YYYYMMDD"
                disabled={isRunning}
              />
            </div>
            
            <button 
              className="gold-btn" 
              onClick={handleRunPremarket}
              disabled={isRunning}
            >
              {isRunning ? '🚀 盘前计算中...' : '🎯 启动盘前决策流'}
            </button>
            
            {isRunning && (
              <button className="sec-btn" onClick={handleCancelTask}>
                🛑 暂停/中止
              </button>
            )}
            
            <button 
              className="sec-btn"
              onClick={() => fetchPremarketResults(tradeDate)}
              disabled={isRunning}
            >
              🔄 刷新快照结果
            </button>
          </div>

          {/* 进度显示 */}
          {isRunning && (
            <div className="progress-container">
              <div className="progress-header">
                <span style={{ color: 'var(--text-secondary)' }}>
                  当前任务状态: <strong style={{ color: 'var(--gold-primary)' }}>{taskStatus === 'running' ? '进行中' : taskStatus}</strong>
                </span>
                <span style={{ color: '#fff', fontWeight: 'bold' }}>{progress}%</span>
              </div>
              <div className="progress-bar-bg">
                <div className="progress-bar-fill" style={{ width: `${progress}%` }}></div>
              </div>
            </div>
          )}

          {/* 极客风格日志控制台 */}
          {(isRunning || logs) && (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: '13px' }}>
                <span style={{ color: 'var(--text-secondary)' }}>🖥️ 任务运行日志控制台</span>
                <span style={{ color: 'var(--text-dark)' }}>增量追加实时流</span>
              </div>
              <div className="terminal-logs" ref={logTerminalRef}>
                {logs.split('\n').map((line, idx) => {
                  let cls = '';
                  if (line.includes('SUCCESS') || line.includes('passed')) cls = 'success';
                  else if (line.includes('ERROR') || line.includes('CRITICAL') || line.includes('failed')) cls = 'error';
                  else if (line.includes('WARNING') || line.includes('warn')) cls = 'warn';
                  return (
                    <p key={idx} className={`terminal-line ${cls}`}>
                      {line}
                    </p>
                  );
                })}
              </div>
            </div>
          )}

          {/* 快照结果卡片 */}
          <div style={{ marginTop: '24px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <h3>🔥 今日盘前 Top20 核心与备选池</h3>
              <span style={{ fontSize: '13px', color: 'var(--text-dark)' }}>
                基准日: {tradeDate} | 记录数: {results.length}
              </span>
            </div>
            
            {results.length === 0 ? (
              <div style={{ padding: '40px', textAlign: 'center', background: 'rgba(0,0,0,0.15)', borderRadius: '12px', marginTop: '16px' }}>
                <span style={{ color: 'var(--text-dark)', fontSize: '15px' }}>
                  💡 暂无该日期策略快照，请选择正确的交易日或启动盘前决策流获取最新评分。
                </span>
              </div>
            ) : (
              <div className="cards-grid">
                {results.map((stock, idx) => (
                  <div key={stock.code} className="stock-card">
                    <div className="card-header">
                      <div className="stock-identity">
                        <span className="stock-name">
                          <span style={{ color: 'var(--gold-primary)', marginRight: '6px' }}>#{idx + 1}</span>
                          {stock.name}
                        </span>
                        <span className="stock-code">{stock.code}</span>
                      </div>
                      <div className="score-badge">
                        <span className="score-val">{stock.score.toFixed(1)}</span>
                        <div className="score-lbl">综合评分</div>
                      </div>
                    </div>

                    <div className="stock-badges">
                      <span className={`level-badge ${stock.layer}`}>候选层 {stock.layer}</span>
                      <span className="concept-badge">题材: {stock.theme || '未知'}</span>
                    </div>

                    <div className="detail-row" style={{ marginTop: '12px' }}>
                      <span className="detail-label">买入触发信号条件</span>
                    </div>
                    <div style={{ background: 'rgba(0,0,0,0.2)', padding: '10px', borderRadius: '8px', fontSize: '13px', color: '#fff', borderLeft: '3px solid var(--gold-primary)', minHeight: '38px', marginBottom: '14px', textAlign: 'left' }}>
                      {stock.buy_trigger_condition || '满足主线高开、成交量健康。'}
                    </div>

                    <div className="detail-row">
                      <span className="detail-label">初排粗排评分</span>
                      <span className="detail-value" style={{ fontFamily: 'var(--font-mono)' }}>
                        {stock.score_details?.first_score?.toFixed(1) || '0.0'}
                      </span>
                    </div>
                    
                    <div className="detail-row">
                      <span className="detail-label">冲突判定与博弈</span>
                      <span className="detail-value" style={{ color: stock.score_details?.conflict_alerts?.length > 0 ? '#f87171' : 'var(--green-primary)' }}>
                        {stock.score_details?.conflict_alerts?.length > 0 ? '检测到冲突' : '正常'}
                      </span>
                    </div>

                    <div className="card-footer">
                      {stock.candidate_bucket === 'watch_11_20' ? (
                        <button 
                          className="sec-btn" 
                          style={{ fontSize: '13px', padding: '6px 14px', cursor: 'not-allowed', color: '#9ca3af' }}
                          disabled
                        >
                          👁️ 观察池不交易
                        </button>
                      ) : stock.candidate_bucket === 'backup_4_10' ? (
                        <button 
                          className="gold-btn" 
                          style={{ fontSize: '13px', padding: '6px 14px', background: 'rgba(255,165,0,0.2)', color: 'var(--gold-primary)' }}
                          onClick={() => handleCloneToPlan(stock)}
                        >
                          ⚠️ 强制提升为计划
                        </button>
                      ) : (
                        <button 
                          className="gold-btn" 
                          style={{ fontSize: '13px', padding: '6px 14px' }}
                          onClick={() => handleCloneToPlan(stock)}
                        >
                          🧬 克隆为买入计划
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 2: 交易账本与持仓 */}
      {activeTab === 'ledger' && (
        <div className="glass-panel">
          <div className="ledger-container">
            {/* 左侧：买入计划 */}
            <div>
              <h2>📝 条件化买入计划</h2>
              <div className="ledger-list">
                {buyPlans.length === 0 ? (
                  <div style={{ padding: '30px', textAlign: 'center', background: 'rgba(0,0,0,0.1)', borderRadius: '12px' }}>
                    <span style={{ color: 'var(--text-dark)', fontSize: '14px' }}>暂无买入计划。可以在首页 Top5 直接克隆生成。</span>
                  </div>
                ) : (
                  buyPlans.map((plan) => (
                    <div key={plan.plan_id} className="ledger-item">
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                        <div>
                          <strong style={{ fontSize: '16px', color: '#fff' }}>{plan.name}</strong>
                          <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-dark)', marginLeft: '8px' }}>{plan.code}</span>
                        </div>
                        <span className="status-badge" style={{ textTransform: 'uppercase', fontSize: '11px', fontWeight: 'bold' }}>
                          {plan.status}
                        </span>
                      </div>
                      
                      <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '8px', textAlign: 'left' }}>
                        {plan.notes || '无特别备忘记录'}
                      </div>
                      
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px', borderTop: '1px solid rgba(255,255,255,0.03)', paddingTop: '8px', marginTop: '8px' }}>
                        <div>
                          <span>预设价: <strong style={{ color: 'var(--gold-primary)', fontFamily: 'var(--font-mono)' }}>{plan.price.toFixed(2)}</strong> 元</span>
                          <span style={{ marginLeft: '12px' }}>预设量: <strong style={{ color: '#fff', fontFamily: 'var(--font-mono)' }}>{plan.quantity}</strong> 股</span>
                        </div>
                        
                        {plan.status === 'planned' && (
                          <div style={{ display: 'flex', gap: '8px' }}>
                            <button 
                              className="gold-btn" 
                              style={{ fontSize: '12px', padding: '4px 10px' }}
                              onClick={() => openBuyDialog(plan)}
                            >
                              🤝 成交录入
                            </button>
                            <button 
                              className="danger-btn" 
                              style={{ fontSize: '12px', padding: '4px 10px' }}
                              onClick={() => handleCancelPlan(plan.plan_id)}
                            >
                              取消
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* 右侧：当前持仓 */}
            <div>
              <h2>💼 个人实盘持仓账本</h2>
              <div className="ledger-list">
                {positions.length === 0 ? (
                  <div style={{ padding: '30px', textAlign: 'center', background: 'rgba(0,0,0,0.1)', borderRadius: '12px' }}>
                    <span style={{ color: 'var(--text-dark)', fontSize: '14px' }}>当前无实盘持仓记录。录入成交后将展示在这里。</span>
                  </div>
                ) : (
                  positions.map((pos) => (
                    <div key={pos.position_id} className="ledger-item" style={{ borderLeft: '4px solid var(--gold-primary)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '8px' }}>
                        <div>
                          <strong style={{ fontSize: '17px', color: '#fff' }}>{pos.name}</strong>
                          <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-dark)', marginLeft: '8px' }}>{pos.code}</span>
                        </div>
                        
                        {pos.adj_factor_at_open ? (
                          <span className="status-badge" style={{ background: 'var(--gold-bg)', border: '1px solid var(--gold-border)', color: 'var(--gold-primary)', fontSize: '11px', fontWeight: 'bold' }}>
                            复权因子: {pos.adj_factor_at_open.toFixed(4)}
                          </span>
                        ) : (
                          <span className="status-badge" style={{ background: 'var(--red-bg)', border: '1px solid rgba(239, 68, 68, 0.3)', color: '#f87171', fontSize: '11px' }}>
                            复权因子缺失 (降级)
                          </span>
                        )}
                      </div>

                      <div className="detail-row">
                        <span className="detail-label">持仓股数 / 可用</span>
                        <span className="detail-value" style={{ fontFamily: 'var(--font-mono)' }}>{pos.quantity} / {pos.available_quantity} 股</span>
                      </div>

                      <div className="detail-row">
                        <span className="detail-label">持仓成本价 / 最新价</span>
                        <span className="detail-value" style={{ fontFamily: 'var(--font-mono)' }}>
                          {pos.cost_price.toFixed(2)} / {pos.current_price.toFixed(2)} 元
                        </span>
                      </div>

                      {pos.adj_factor_basis_date && (
                        <div className="detail-row">
                          <span className="detail-label">因子获取基准日</span>
                          <span className="detail-value" style={{ fontFamily: 'var(--font-mono)', color: 'var(--gold-primary)' }}>{pos.adj_factor_basis_date}</span>
                        </div>
                      )}

                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '12px', borderTop: '1px solid rgba(255,255,255,0.03)', paddingTop: '10px' }}>
                        <div>
                          <span style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>累计盈亏: </span>
                          <span className={`pnl-pill ${pos.realized_pnl >= 0 ? 'positive' : 'negative'}`}>
                            {pos.realized_pnl >= 0 ? '+' : ''}{pos.realized_pnl.toFixed(2)} 元
                          </span>
                        </div>
                        
                        {pos.status === 'open' && (
                          <button 
                            className="gold-btn"
                            style={{ fontSize: '12px', padding: '4px 10px', background: 'linear-gradient(135deg, #f87171 0%, #ef4444 100%)', color: '#fff' }}
                            onClick={() => openSellDialog(pos)}
                          >
                            🚪 卖出平仓
                          </button>
                        )}
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 3: 系统设置与配置 */}
      {activeTab === 'settings' && (
        <div className="glass-panel">
          <h2>⚙️ Hot Stock Agent 系统配置中心</h2>
          
          <div className="settings-grid">
            <div className="settings-col">
              <h3>🔑 数据源授权 & 限速配置</h3>
              
              <div className="input-group">
                <span className="input-label">Tushare Token</span>
                <input 
                  type="password" 
                  className="glow-input" 
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="输入您的 Tushare 接口令牌"
                />
              </div>

              <div className="input-group" style={{ marginTop: '8px' }}>
                <span className="input-label">Tushare 限流阈值 (QPM / 每分钟限制数)</span>
                <input 
                  type="number" 
                  className="glow-input" 
                  value={qpm}
                  onChange={(e) => setQpm(parseInt(e.target.value))}
                  placeholder="默认 60 QPM"
                />
              </div>

              <div style={{ display: 'flex', gap: '12px', marginTop: '12px' }}>
                <button className="gold-btn" onClick={handleSaveSettings} disabled={isSavingSettings}>
                  💾 保存全局配置
                </button>
                <button className="sec-btn" onClick={handleTestToken} disabled={isTestingToken}>
                  🔌 连通性校验一键测试
                </button>
              </div>
            </div>

            <div className="settings-col">
              <h3>🔔 消息提醒与 Windows 系统通知</h3>
              
              <div className="input-group">
                <span className="input-label">盯盘止盈止损通知通道</span>
                <select 
                  className="glow-input" 
                  value={notification}
                  onChange={(e) => setNotification(parseInt(e.target.value))}
                >
                  <option value={0}>仅网页声音警报与 Toast 弹窗 (推荐)</option>
                  <option value={1}>启用 Windows 原生 System Toast 通知</option>
                </select>
              </div>

              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '16px', borderRadius: '12px', border: '1px dashed var(--card-border)', fontSize: '13px', color: 'var(--text-secondary)', marginTop: '8px', lineHeight: '1.6' }}>
                💡 <strong>关于 Windows 提醒降级防线：</strong><br />
                在 Windows 10/11 本地单用户环境下，若本地 toast 通知环境或 Python `winrt` 包加载出错，系统会自动静默降级为“网页端声音与气泡弹窗”，绝不卡死盯盘主线程。
              </div>
            </div>
          </div>

          {/* 🌌 Tushare 历史行情增量同步管理 */}
          <div className="settings-sync-panel" style={{ marginTop: '24px', borderTop: '1px solid rgba(255,255,255,0.08)', paddingTop: '24px' }}>
            <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', margin: '0 0 10px 0' }}>🌌 Tushare 历史行情增量同步管理</h3>
            <p style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '16px', lineHeight: '1.5' }}>
              本机行情数据同步面板，支持按交易日切片批量拉取近 3 年全市场 A 股日线数据、复权因子及基本指标。自带 QPM 限速保护及 SQLite-sync_progress 断点记忆。
            </p>
            
            <div style={{ display: 'flex', gap: '20px', alignItems: 'center', background: 'rgba(255,255,255,0.02)', border: '1px solid var(--card-border)', padding: '20px', borderRadius: '14px', marginBottom: '16px' }}>
              <div style={{ flex: 1 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '8px', fontSize: '14px' }}>
                  <span>同步状态: <strong style={{ 
                    color: syncStatus === 'running' ? 'var(--gold-primary)' : 
                           ['success', 'completed'].includes(syncStatus) ? 'var(--green-primary)' : 
                           syncStatus === 'paused' ? '#e11d48' :
                           syncStatus === 'failed' ? '#ef4444' : 'var(--text-dark)'
                  }}>
                    {syncStatus === 'running' ? '⏳ 同步运行中' : 
                     ['success', 'completed'].includes(syncStatus) ? '✅ 同步已完成' : 
                     syncStatus === 'paused' ? '⏸️ 同步已暂停' : 
                     syncStatus === 'failed' ? '❌ 同步失败' : '💤 待机'}
                  </strong></span>
                  <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 'bold' }}>{syncProgress}%</span>
                </div>
                <div className="progress-bar-bg" style={{ height: '10px', background: 'rgba(255,255,255,0.05)', borderRadius: '5px', overflow: 'hidden' }}>
                  <div className="progress-bar-fill" style={{ 
                    width: `${syncProgress}%`, 
                    height: '100%',
                    borderRadius: '5px',
                    transition: 'width 0.3s ease',
                    background: syncStatus === 'failed' ? 'linear-gradient(90deg, #ef4444 0%, #b91c1c 100%)' : 'linear-gradient(90deg, var(--gold-primary) 0%, #f59e0b 100%)' 
                  }}></div>
                </div>
              </div>
              
              <div style={{ display: 'flex', gap: '10px' }}>
                <button 
                  className="gold-btn" 
                  onClick={handleRunSync} 
                  disabled={isSyncing}
                  style={{ whiteSpace: 'nowrap', padding: '10px 18px', fontSize: '13px' }}
                >
                  🚀 {syncStatus === 'paused' ? '续跑数据同步' : '一键补齐数据缺口'}
                </button>
                {isSyncing && (
                  <button 
                    className="sec-btn" 
                    onClick={handleCancelSync}
                    style={{ whiteSpace: 'nowrap', border: '1px solid rgba(239, 68, 68, 0.4)', color: '#f87171', padding: '10px 18px', fontSize: '13px' }}
                  >
                    ⏸️ 暂停同步
                  </button>
                )}
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '16px', fontSize: '13px', color: 'var(--text-secondary)' }}>
              <span>📅 上次同步断点日期: <strong style={{ color: '#fff', fontFamily: 'var(--font-mono)' }}>{lastSyncDate}</strong></span>
              <span>⚠️ 同步完成自动重算行情前复权价格 (QFQ)</span>
            </div>

            {/* 控制台终端 */}
            {(isSyncing || syncLogs) && (
              <div style={{ marginTop: '20px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px', fontSize: '13px' }}>
                  <span style={{ color: 'var(--text-secondary)' }}>🖥️ 数据同步实时追加日志终端</span>
                  <span style={{ color: 'var(--text-dark)' }}>增量追加实时流</span>
                </div>
                <div className="terminal-logs" style={{ height: '180px', background: 'rgba(0, 0, 0, 0.45)' }} ref={syncLogTerminalRef}>
                  {syncLogs.split('\n').map((line, idx) => {
                    let cls = '';
                    if (line.includes('SUCCESS') || line.includes('passed') || line.includes('✅') || line.includes('成功')) cls = 'success';
                    else if (line.includes('ERROR') || line.includes('CRITICAL') || line.includes('failed') || line.includes('失败')) cls = 'error';
                    else if (line.includes('WARNING') || line.includes('warn') || line.includes('警告')) cls = 'warn';
                    return (
                      <p key={idx} className={`terminal-line ${cls}`} style={{ margin: '3px 0', fontSize: '12px' }}>
                        {line}
                      </p>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 4: 策略记忆回测中心 */}
      {activeTab === 'backtest' && (
        <div className="glass-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h2>🔬 盘前 Top5 策略记忆前向表现回测</h2>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              <span className="input-label" style={{ margin: 0 }}>时间跨度</span>
              <select 
                className="glow-input" 
                style={{ width: '120px', padding: '6px', height: '36px' }}
                value={backtestTimeFrame}
                onChange={(e) => setBacktestTimeFrame(e.target.value)}
              >
                <option value="all">全部历史</option>
                <option value="1w">最近 1 周</option>
                <option value="1m">最近 1 个月</option>
                <option value="1y">最近 1 年</option>
              </select>
              
              <button 
                className="gold-btn" 
                style={{ fontSize: '13px', padding: '8px 16px', height: '36px' }}
                onClick={handleRecomputeBacktest}
                disabled={isRecomputingBacktest}
              >
                {isRecomputingBacktest ? '⚙️ 重算并更新中...' : '🔄 一键更新收益重算'}
              </button>
            </div>
          </div>
          
          <p style={{ fontSize: '13.5px', color: 'var(--text-secondary)', marginBottom: '24px', lineHeight: '1.6', textAlign: 'left' }}>
            💡 <strong>策略记忆归因防污染机制 (v3修订)：</strong>系统定期将历史盘前 Top5 快照在未来 1d/3d/5d/10d 的收益率进行回测。若快照日期距离当前最大行情日不足 10 日，10d 周期自动设为 <code>pending</code> 并<strong>物理排除在统计范围外</strong>，严禁将 pending 项计为 0 收益或失败，杜绝胜率数据污染。
          </p>

          {/* 1. 综合胜率大卡片 */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px', marginBottom: '30px' }}>
            {['1d', '3d', '5d', '10d'].map((period) => {
              const data = backtestStats?.metrics?.[period] || { count: 0, win_rate: 0.0, avg_pnl: 0.0 };
              const winRatePct = (data.win_rate * 100).toFixed(1);
              const avgPnlPct = (data.avg_pnl * 100).toFixed(2);
              
              return (
                <div key={period} className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
                  <div style={{ color: 'var(--gold-primary)', fontWeight: 'bold', fontSize: '15px', textTransform: 'uppercase', marginBottom: '8px' }}>
                    前向 {period} 表现
                  </div>
                  <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#fff', margin: '10px 0' }}>
                    {winRatePct}%
                  </div>
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '4px' }}>
                    综合胜率 ({data.count} 样本)
                  </div>
                  <div style={{ fontSize: '14px', fontWeight: 'bold', color: data.avg_pnl >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                    平均收益: {data.avg_pnl >= 0 ? '+' : ''}{avgPnlPct}%
                  </div>
                </div>
              );
            })}
          </div>

          <div className="ledger-container" style={{ display: 'grid', gridTemplateColumns: '1.2fr 0.8fr', gap: '20px' }}>
            {/* 左侧：题材题材归因 */}
            <div>
              <h3 style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                🔥 策略记忆题材概念优势前向归因 (Top 15)
                <span style={{ fontSize: '12px', color: 'var(--text-dark)', fontWeight: 'normal' }}>按 3d 周期综合核算</span>
              </h3>
              
              <div style={{ background: 'rgba(0,0,0,0.15)', borderRadius: '12px', border: '1px solid var(--card-border)', overflow: 'hidden' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
                  <thead>
                    <tr style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--card-border)', color: 'var(--text-secondary)' }}>
                      <th style={{ padding: '12px 16px' }}>核心题材名称</th>
                      <th style={{ padding: '12px 16px' }}>样本快照数</th>
                      <th style={{ padding: '12px 16px' }}>3d 已结转</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>3d 前向胜率</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>3d 平均收益</th>
                    </tr>
                  </thead>
                  <tbody>
                    {!backtestStats?.theme_attribution || backtestStats.theme_attribution.length === 0 ? (
                      <tr>
                        <td colSpan="5" style={{ padding: '30px', textAlign: 'center', color: 'var(--text-dark)' }}>
                          暂无题材前向归因数据，请重算或拓展盘前快照。
                        </td>
                      </tr>
                    ) : (
                      backtestStats.theme_attribution.map((item, idx) => (
                        <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', color: '#fff' }}>
                          <td style={{ padding: '12px 16px', fontWeight: 'bold' }}>{item.theme}</td>
                          <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{item.samples}</td>
                          <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{item.completed_3d}</td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: 'var(--gold-primary)' }}>
                            {(item.win_rate_3d * 100).toFixed(1)}%
                          </td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: item.avg_pnl_3d >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                            {item.avg_pnl_3d >= 0 ? '+' : ''}{(item.avg_pnl_3d * 100).toFixed(2)}%
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* 右侧：候选层归因与物理物理屏蔽 */}
            <div>
              <h3 style={{ marginBottom: '12px' }}>📊 评分候选分层池表现归因</h3>
              
              <div style={{ background: 'rgba(0,0,0,0.15)', borderRadius: '12px', border: '1px solid var(--card-border)', overflow: 'hidden', marginBottom: '24px' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
                  <thead>
                    <tr style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--card-border)', color: 'var(--text-secondary)' }}>
                      <th style={{ padding: '12px 16px' }}>候选层</th>
                      <th style={{ padding: '12px 16px' }}>结转样本</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>3d 胜率</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>3d 平均</th>
                    </tr>
                  </thead>
                  <tbody>
                    {!backtestStats?.layer_attribution || backtestStats.layer_attribution.length === 0 ? (
                      <tr>
                        <td colSpan="4" style={{ padding: '30px', textAlign: 'center', color: 'var(--text-dark)' }}>
                          暂无层级归因。
                        </td>
                      </tr>
                    ) : (
                      backtestStats.layer_attribution.map((item, idx) => (
                        <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', color: '#fff' }}>
                          <td style={{ padding: '12px 16px' }}>
                            <span className={`level-badge ${item.layer}`} style={{ padding: '3px 8px', fontSize: '11px' }}>
                              候选层 {item.layer}
                            </span>
                          </td>
                          <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{item.completed_3d}</td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: 'var(--gold-primary)' }}>
                            {(item.win_rate_3d * 100).toFixed(1)}%
                          </td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: item.avg_pnl_3d >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                            {item.avg_pnl_3d >= 0 ? '+' : ''}{(item.avg_pnl_3d * 100).toFixed(2)}%
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              {/* 物理屏蔽历史重放回测按钮 */}
              <div style={{ background: 'rgba(239, 68, 68, 0.05)', border: '1px solid rgba(239, 68, 68, 0.2)', padding: '20px', borderRadius: '14px', textAlign: 'center' }}>
                <h4 style={{ color: '#ef4444', margin: '0 0 10px 0', fontSize: '15px' }}>🚨 历史行情回测重演沙盒</h4>
                <p style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '16px', lineHeight: '1.5' }}>
                  由于行情数据库 DuckDB 在多进程写操作下会产生写锁死冲突，为保障实盘辅助系统的绝对安全，历史行情重演与蒙特卡洛回测已被物理屏蔽。
                </p>
                <button 
                  className="sec-btn"
                  style={{ border: '1px solid #ef4444', color: '#ef4444', background: 'transparent', cursor: 'not-allowed', width: '100%', fontSize: '13px' }}
                  onClick={() => addToast('error', '安全拦截：根据 Web 系统 V2 架构约束，已物理屏蔽“历史行情重演回测”，防止并发读写锁冲突与盘中盯盘主循环挂起。')}
                >
                  🔒 开启历史回测重演 (已锁死)
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 弹窗：成交确认录入 */}
      {showBuyDialog && selectedPlanForBuy && (
        <div className="glass-modal-overlay">
          <div className="glass-modal">
            <div className="modal-header">
              <span className="modal-title">🤝 买入成交记录确认录入</span>
            </div>
            
            <div className="modal-body">
              <div style={{ background: 'rgba(0,0,0,0.2)', padding: '12px', borderRadius: '8px', fontSize: '14px', borderLeft: '3px solid var(--gold-primary)' }}>
                <strong>股票代码：</strong> {selectedPlanForBuy.code} <br />
                <strong>股票名称：</strong> {selectedPlanForBuy.name}
              </div>

              <div className="input-group">
                <span className="input-label">实际成交价 (元)</span>
                <input 
                  type="number" 
                  step="0.01"
                  className="glow-input" 
                  value={buyPrice}
                  onChange={(e) => setBuyPrice(e.target.value)}
                />
              </div>

              <div className="input-group">
                <span className="input-label">实际成交量 (股)</span>
                <input 
                  type="number" 
                  step="100"
                  className="glow-input" 
                  value={buyQty}
                  onChange={(e) => setBuyQty(e.target.value)}
                />
              </div>

              <div className="input-group">
                <span className="input-label">成交时间 (YYYY-MM-DD HH:MM:SS)</span>
                <input 
                  type="text" 
                  className="glow-input" 
                  value={buyDate}
                  onChange={(e) => setBuyDate(e.target.value)}
                />
              </div>
            </div>

            <div className="modal-footer">
              <button className="sec-btn" onClick={() => setShowBuyDialog(false)}>
                取消
              </button>
              <button className="gold-btn" onClick={handleConfirmBuy} disabled={isConfirmingBuy}>
                {isConfirmingBuy ? '录入中...' : '确认买入成交'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 弹窗：平仓确认录入 */}
      {showSellDialog && selectedPosForSell && (
        <div className="glass-modal-overlay">
          <div className="glass-modal">
            <div className="modal-header">
              <span className="modal-title">🚪 卖出平仓确认录入</span>
            </div>
            
            <div className="modal-body">
              <div style={{ background: 'rgba(0,0,0,0.2)', padding: '12px', borderRadius: '8px', fontSize: '14px', borderLeft: '3px solid #ef4444' }}>
                <strong>股票名称：</strong> {selectedPosForSell.name} ({selectedPosForSell.code}) <br />
                <strong>持仓股数 / 可用：</strong> {selectedPosForSell.available_quantity} 股
              </div>

              <div className="input-group">
                <span className="input-label">实际卖出价 (元)</span>
                <input 
                  type="number" 
                  step="0.01"
                  className="glow-input" 
                  value={sellPrice}
                  onChange={(e) => setSellPrice(e.target.value)}
                />
              </div>

              <div className="input-group">
                <span className="input-label">卖出数量 (股)</span>
                <input 
                  type="number" 
                  step="100"
                  className="glow-input" 
                  value={sellQty}
                  onChange={(e) => setSellQty(e.target.value)}
                />
              </div>

              <div className="input-group">
                <span className="input-label">平仓时间 (YYYY-MM-DD HH:MM:SS)</span>
                <input 
                  type="text" 
                  className="glow-input" 
                  value={sellDate}
                  onChange={(e) => setSellDate(e.target.value)}
                />
              </div>
            </div>

            <div className="modal-footer">
              <button className="sec-btn" onClick={() => setShowSellDialog(false)}>
                取消
              </button>
              <button 
                className="gold-btn" 
                style={{ background: 'linear-gradient(135deg, #f87171 0%, #ef4444 100%)', color: '#fff' }}
                onClick={handleConfirmSell} 
                disabled={isConfirmingSell}
              >
                {isConfirmingSell ? '录入中...' : '确认平仓成交'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 弹窗：备选池提升原由确认 */}
      {showUpgradeDialog && selectedStockForUpgrade && (
        <div className="glass-modal-overlay">
          <div className="glass-modal">
            <div className="modal-header">
              <span className="modal-title">⚠️ 备选池强行提升为计划</span>
            </div>
            
            <div className="modal-body">
              <div style={{ background: 'rgba(239, 68, 68, 0.1)', padding: '12px', borderRadius: '8px', fontSize: '13px', color: '#f87171', borderLeft: '3px solid #ef4444', marginBottom: '16px' }}>
                个股 <strong>{selectedStockForUpgrade.name} ({selectedStockForUpgrade.code})</strong> 位于备选池（Top 4-10）。<br/>
                根据系统风控纪律，禁止一键克隆该层级个股。如需建仓，必须填写强有力的逻辑原由以强制提升。
              </div>

              <div className="input-group">
                <span className="input-label">强制提升原由 (至少 10 个字)</span>
                <textarea 
                  className="glow-input" 
                  rows="4"
                  value={upgradeReason}
                  onChange={(e) => setUpgradeReason(e.target.value)}
                  placeholder="例如：主线分歧严重，但该股具备极强的辨识度和换手承接能力..."
                />
              </div>
            </div>

            <div className="modal-footer">
              <button className="sec-btn" onClick={() => setShowUpgradeDialog(false)}>
                放弃提升
              </button>
              <button className="gold-btn" onClick={handleConfirmUpgrade}>
                提交提升计划
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 自定义 Toast 通告气泡 */}
      <div className="toast-container">
        {toasts.map((t) => (
          <div key={t.id} className={`custom-toast ${t.type}`}>
            <span>
              {t.type === 'success' ? '✅' : t.type === 'error' ? '❌' : '⚠️'}
            </span>
            <span>{t.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export default App;

