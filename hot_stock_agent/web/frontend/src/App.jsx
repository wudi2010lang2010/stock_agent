import { useState, useEffect, useRef } from 'react'
import './App.css'

const API_BASE = '/api/v1';

function App() {
  const [activeTab, setActiveTab] = useState('workbench');
  
  // 系统设置状态
  const [token, setToken] = useState('');
  const [qpm, setQpm] = useState(60);
  const [notification, setNotification] = useState(0);
  const [llmProvider, setLlmProvider] = useState('');
  const [llmApiBase, setLlmApiBase] = useState('');
  const [llmApiKey, setLlmApiKey] = useState('');
  const [llmModel, setLlmModel] = useState('');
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
  const [sellReason, setSellReason] = useState('');
  const [sellDisciplineTag, setSellDisciplineTag] = useState('manual_other');
  const [sellNotes, setSellNotes] = useState('');
  const [sellFee, setSellFee] = useState('');
  const [sellTax, setSellTax] = useState('');
  const [isConfirmingSell, setIsConfirmingSell] = useState(false);

  // 交易复盘状态
  const [reviewData, setReviewData] = useState(null);
  const [reviewWindow, setReviewWindow] = useState('1m');
  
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
  
  // P-2 盘前决策 DTO 状态
  const [decisionData, setDecisionData] = useState(null);
  const [isLoadingDecision, setIsLoadingDecision] = useState(false);
  const [isRunningAIReview, setIsRunningAIReview] = useState(false);
  const [aiReviewStatus, setAiReviewStatus] = useState('idle'); // idle | loading | success | failed | not_configured

  // 回测与策略记忆状态
  const [backtestTimeFrame, setBacktestTimeFrame] = useState('1m');
  const [backtestHorizon, setBacktestHorizon] = useState(5);
  const [backtestStats, setBacktestStats] = useState(null);
  const [isRecomputingBacktest, setIsRecomputingBacktest] = useState(false);

  // P-6 每日交易驾驶舱状态
  const [dailyDashboard, setDailyDashboard] = useState(null);
  const [dailyDashboardLoading, setDailyDashboardLoading] = useState(false);
  const [dailyDashboardError, setDailyDashboardError] = useState(null);

  // P7 盘后复盘状态
  const [postmarketReview, setPostmarketReview] = useState(null);
  const [postmarketLoading, setPostmarketLoading] = useState(false);
  const [postmarketError, setPostmarketError] = useState('');

  // P7.5 定时任务状态
  const [schedulerData, setSchedulerData] = useState(null);

  // P7.5 盘中雷达状态
  const [intradayCheckpoint, setIntradayCheckpoint] = useState(null);
  const [intradaySectorRadar, setIntradaySectorRadar] = useState(null);
  const [intradayNewsRadar, setIntradayNewsRadar] = useState(null);

  // P-3 持仓仪表盘状态
  const [dashboardData, setDashboardData] = useState(null);
  const [isLoadingDashboard, setIsLoadingDashboard] = useState(false);
  const [showExitStrategyDialog, setShowExitStrategyDialog] = useState(false);
  const [selectedPosForStrategy, setSelectedPosForStrategy] = useState(null);
  const [strategyForm, setStrategyForm] = useState({});
  const [isSavingStrategy, setIsSavingStrategy] = useState(false);
  const [isRunningMonitor, setIsRunningMonitor] = useState(false);
  const [lastMonitorResult, setLastMonitorResult] = useState(null);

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

  // 恢复运行中/最近完成的任务
  async function resumeRunningTask(date) {
    // 优先从 localStorage 恢复上次运行的 task_id
    const saved = localStorage.getItem('hsa_last_task');
    if (saved) {
      try {
        const { taskId: savedId, date: savedDate } = JSON.parse(saved);
        if (savedDate === date) {
          // 尝试恢复
          const res = await fetch(`${API_BASE}/tasks/${savedId}`);
          if (res.ok) {
            const data = await res.json();
            if (data.status === 'running') {
              setTaskId(savedId);
              setIsRunning(true);
              setProgress(data.progress || 50);
              setLogs(data.logs || '');
              startTaskPoller(savedId);
              return;
            }
          }
        }
      } catch (e) { console.error('Failed to resume task:', e); }
    }

    // 兜底：查询后端是否有正在运行的工作流
    try {
      const res = await fetch(`${API_BASE}/premarket/runs?trade_date=${date}`);
      if (!res.ok) return;
      const data = await res.json();
      const runningRun = data.runs?.find(r => r.status === 'running' && r.task_id);
      if (runningRun) {
        setTaskId(runningRun.task_id);
        setIsRunning(true);
        setProgress(50);
        startTaskPoller(runningRun.task_id);
      }
    } catch { /* ignore resume errors */ }
  }

  // 1. 初始化时获取系统配置、买入计划、持仓列表、盘前预测结果
  useEffect(() => {
    fetchSettings();
    fetchBuyPlans();
    fetchPositions();
    fetchSyncStatus();
    // eslint-disable-next-line react-hooks/set-state-in-effect
    resumeRunningTask(tradeDate);

    return () => {
      if (pollerRef.current) clearInterval(pollerRef.current);
      if (syncPollerRef.current) clearInterval(syncPollerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 警报高频轮询与盘中价格刷新 (警报 5 秒，持仓 10 秒)
  const pollingMountedRef = useRef(false);
  useEffect(() => {
    if (pollingMountedRef.current) return;
    pollingMountedRef.current = true;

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
        setLlmProvider(data.llm_provider || '');
        setLlmApiBase(data.llm_api_base || '');
        setLlmApiKey(data.llm_api_key || '');
        setLlmModel(data.llm_model || '');
      }
    } catch (e) { console.error(e);
      addToast('error', '获取系统设置失败，请检查后端 API');
    }
  };

  // 保存设置
  const handleSaveSettings = async () => {
    setIsSavingSettings(true);
    try {
      // 仅发送有实际内容的字段，避免空值 / 脱敏值覆盖现有配置
      const body = {
        qpm_limit: qpm,
        windows_notification_enabled: notification,
      };
      if (token && token !== '******') body.tushare_token = token;
      if (llmProvider) body.llm_provider = llmProvider;
      if (llmApiBase) body.llm_api_base = llmApiBase;
      if (llmApiKey && llmApiKey !== '******') body.llm_api_key = llmApiKey;
      if (llmModel) body.llm_model = llmModel;

      const res = await fetch(`${API_BASE}/settings`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      if (res.ok) {
        addToast('success', '配置保存成功！');
        fetchSettings(); // 刷新以显示脱敏值
      } else {
        const err = await res.json().catch(() => ({}));
        addToast('error', err.detail || '配置保存失败，状态码: ' + res.status);
      }
    } catch (e) { console.error(e);
      addToast('error', '连接服务器失败，请确认后端服务已启动 (后端服务)');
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
      addToast('error', '连接后端超时，请检查后端是否启动 (后端服务)');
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

  // 拉取策略记忆仪表盘（P4）
  async function fetchBacktestStats(window = '1m', horizon = 5) {
    try {
      const res = await fetch(`${API_BASE}/strategy-memory/dashboard?window=${window}&horizon=${horizon}`);
      if (res.ok) {
        const data = await res.json();
        setBacktestStats(data);
      }
    } catch (e) { console.error(e);
      console.error('获取策略记忆统计失败:', e);
    }
  };

  // P-3 拉取持仓仪表盘数据
  async function fetchDashboard() {
    setIsLoadingDashboard(true);
    try {
      const res = await fetch(`${API_BASE}/trading/position-dashboard`);
      if (res.ok) {
        const data = await res.json();
        setDashboardData(data);
      }
    } catch (e) { console.error(e);
      addToast('error', '获取持仓仪表盘数据失败');
    } finally {
      setIsLoadingDashboard(false);
    }
  };

  // P5 拉取交易复盘数据
  async function fetchReviewData(window = '1m') {
    try {
      const res = await fetch(`${API_BASE}/trading/trade-review?window=${window}`);
      if (res.ok) {
        const data = await res.json();
        setReviewData(data);
      }
    } catch (e) { console.error(e);
      addToast('error', '获取交易复盘数据失败');
    }
  };

  // P-3 打开离场策略编辑 Dialog
  const openExitStrategyDialog = (pos) => {
    setSelectedPosForStrategy(pos);
    setStrategyForm({
      stop_loss_pct: pos.stop_loss_pct ?? '',
      target_profit_pct: pos.target_profit_pct ?? '',
      trailing_trigger_pct: pos.trailing_trigger_pct ?? '',
      trailing_drawdown_pct: pos.trailing_drawdown_pct ?? '',
    });
    setShowExitStrategyDialog(true);
  };

  // P-3 保存离场策略
  const handleSaveExitStrategy = async () => {
    if (!selectedPosForStrategy) return;
    setIsSavingStrategy(true);
    const body = {};
    if (strategyForm.stop_loss_pct !== '') body.stop_loss_pct = parseFloat(strategyForm.stop_loss_pct);
    if (strategyForm.target_profit_pct !== '') body.target_profit_pct = parseFloat(strategyForm.target_profit_pct);
    if (strategyForm.trailing_trigger_pct !== '') body.trailing_trigger_pct = parseFloat(strategyForm.trailing_trigger_pct);
    if (strategyForm.trailing_drawdown_pct !== '') body.trailing_drawdown_pct = parseFloat(strategyForm.trailing_drawdown_pct);
    try {
      const res = await fetch(`${API_BASE}/trading/positions/${selectedPosForStrategy.position_id}/exit-strategy`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        addToast('success', `离场策略已更新`);
        setShowExitStrategyDialog(false);
        fetchDashboard();
      } else {
        const err = await res.json();
        addToast('error', err.detail || '保存策略失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    } finally {
      setIsSavingStrategy(false);
    }
  };

  // P-3 手动触发盯盘
  const handleRunMonitorOnce = async () => {
    if (isRunningMonitor) return;
    setIsRunningMonitor(true);
    setLastMonitorResult(null);
    try {
      const res = await fetch(`${API_BASE}/trading/monitor/run-once`, { method: 'POST' });
      if (res.ok) {
        const data = await res.json();
        setLastMonitorResult(data);
        addToast('success', `盯盘完成：检查 ${data.positions_checked} 个持仓，创建 ${data.alerts_created} 个提醒`);
        fetchDashboard();
      } else {
        addToast('error', '盯盘执行失败');
      }
    } catch (e) { console.error(e);
      addToast('error', '网络异常');
    } finally {
      setIsRunningMonitor(false);
    }
  };

  // P4: 一键同步快照 → 前向收益 → 聚合指标
  const handleRecomputeBacktest = async () => {
    if (isRecomputingBacktest) return;
    setIsRecomputingBacktest(true);
    addToast('success', '🔄 开始 P4 策略记忆同步与收益重算...');
    try {
      // 1) 同步策略快照
      const syncRes = await fetch(`${API_BASE}/strategy-memory/sync`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      if (!syncRes.ok) throw new Error('同步失败');
      const syncData = await syncRes.json();

      // 2) 计算前向收益
      const outRes = await fetch(`${API_BASE}/strategy-memory/compute-outcomes`, { method: 'POST' });
      if (!outRes.ok) throw new Error('收益计算失败');
      const outData = await outRes.json();

      // 3) 重算聚合指标
      const metRes = await fetch(`${API_BASE}/strategy-memory/rebuild-metrics`, { method: 'POST' });
      if (!metRes.ok) throw new Error('指标重算失败');
      const metData = await metRes.json();

      addToast('success', `✨ 策略记忆重算成功！同步 ${syncData.items_created + syncData.items_updated} 项，收益 ${outData.computed} 条，指标 ${metData.metrics_written} 组`);
      fetchBacktestStats(backtestTimeFrame, backtestHorizon);
    } catch (e) { console.error(e);
      addToast('error', '重算失败: ' + e.message);
    } finally {
      setIsRecomputingBacktest(false);
    }
  };

  // 监听 Tab 切换到回测面板，自动拉取数据
  useEffect(() => {
    if (activeTab === 'backtest') {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchBacktestStats(backtestTimeFrame, backtestHorizon);
    }
  }, [activeTab, backtestTimeFrame, backtestHorizon]);

  // 监听 Tab 切换到今日工作台，自动拉取驾驶舱
  useEffect(() => {
    if (activeTab === 'workbench') {
      fetchDailyDashboard();
      fetchPostmarketReview();
      fetchSchedulerJobs();
    }
  }, [activeTab]);

  // P6 每日交易驾驶舱
  const fetchDailyDashboard = async () => {
    setDailyDashboardLoading(true);
    setDailyDashboardError(null);
    try {
      const res = await fetch(`${API_BASE}/daily-dashboard`);
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || '每日驾驶舱加载失败');
      }
      setDailyDashboard(data);
    } catch (err) {
      setDailyDashboardError(err.message || '每日驾驶舱加载失败');
    } finally {
      setDailyDashboardLoading(false);
    }
  };

  // P7 盘后复盘
  const fetchPostmarketReview = async () => {
    try {
      setPostmarketError('');
      const response = await fetch(`${API_BASE}/postmarket-review`);
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || '读取盘后复盘失败');
      }
      setPostmarketReview(data);
    } catch (error) {
      setPostmarketError(error.message);
    }
  };

  const handleGeneratePostmarketReview = async (force = false) => {
    try {
      setPostmarketLoading(true);
      setPostmarketError('');
      const response = await fetch(`${API_BASE}/postmarket-review/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ force }),
      });
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || '生成盘后复盘失败');
      }
      setPostmarketReview(data);
      await fetchDailyDashboard();
    } catch (error) {
      setPostmarketError(error.message);
    } finally {
      setPostmarketLoading(false);
    }
  };

  // P7.5 定时任务
  const fetchSchedulerJobs = async () => {
    try {
      const res = await fetch(`${API_BASE}/scheduler/jobs`);
      if (res.ok) {
        setSchedulerData(await res.json());
      }
    } catch (e) { console.error(e); }
  };

  const handleSchedulerToggle = async (enabled) => {
    try {
      const res = await fetch(`${API_BASE}/scheduler/enabled`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      if (res.ok) {
        await fetchSchedulerJobs();
      }
    } catch (e) { console.error(e); }
  };

  const handleSchedulerJobToggle = async (jobId, enabled) => {
    try {
      await fetch(`${API_BASE}/scheduler/jobs/${jobId}/enabled`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled }),
      });
      await fetchSchedulerJobs();
    } catch (e) { console.error(e); }
  };

  const handleSchedulerRunOnce = async (jobId) => {
    try {
      const res = await fetch(`${API_BASE}/scheduler/jobs/${jobId}/run-once`, { method: 'POST' });
      if (res.ok) {
        addToast('success', '任务已提交执行');
        await fetchSchedulerJobs();
      }
    } catch (e) { console.error(e); }
  };

  // P7.5 盘中雷达
  const fetchIntradayRadar = async () => {
    try {
      const [cpRes, sectorRes, newsRes] = await Promise.all([
        fetch(`${API_BASE}/intraday/checkpoints/latest`),
        fetch(`${API_BASE}/intraday/sector-radar/latest`),
        fetch(`${API_BASE}/intraday/news-radar/latest`),
      ]);
      if (cpRes.ok) setIntradayCheckpoint((await cpRes.json()).checkpoint);
      if (sectorRes.ok) setIntradaySectorRadar(await sectorRes.json());
      if (newsRes.ok) setIntradayNewsRadar(await newsRes.json());
    } catch (e) { console.error(e); }
  };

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

  // P-2 拉取盘前决策 DTO
  async function fetchPremarketDecision(date) {
    setIsLoadingDecision(true);
    try {
      const res = await fetch(`${API_BASE}/premarket/decision?trade_date=${date}`);
      if (res.ok) {
        const data = await res.json();
        setDecisionData(data);
      } else {
        addToast('error', '获取盘前决策数据失败');
      }
    } catch (e) {
      console.error('获取盘前决策 DTO 失败:', e);
    } finally {
      setIsLoadingDecision(false);
    }
  }

  // P-2 AI 评审
  const handleRunAIReview = async () => {
    if (!decisionData?.run?.run_id || isRunningAIReview) return;
    setIsRunningAIReview(true);
    setAiReviewStatus('loading');
    try {
      const res = await fetch(`${API_BASE}/premarket/ai-review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          trade_date: decisionData.trade_date,
          run_id: decisionData.run.run_id,
          scope: 'premarket_decision'
        })
      });
      if (res.ok) {
        const data = await res.json();
        if (data.status === 'not_configured') {
          setAiReviewStatus('not_configured');
          addToast('warn', 'AI 评审未配置: ' + (data.message || '请在系统设置中配置大模型服务'));
        } else if (data.status === 'success') {
          setAiReviewStatus('success');
          addToast('success', 'AI 盘前复核完成！');
          fetchPremarketDecision(tradeDate);
        } else {
          setAiReviewStatus('failed');
          addToast('error', 'AI 评审失败: ' + (data.message || '未知错误'));
        }
      } else {
        setAiReviewStatus('failed');
      }
    } catch {
      setAiReviewStatus('failed');
      addToast('error', 'AI 评审请求异常');
    } finally {
      setIsRunningAIReview(false);
    }
  };

  // 轮询任务状态
  // 拉起盘前筛选后台任务
  const handleRunPremarket = async () => {
    if (isRunning) return;
    setIsRunning(true);
    setProgress(0);
    setLogs('');
    localStorage.removeItem('hsa_last_task');

    try {
      const res = await fetch(`${API_BASE}/premarket/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ trade_date: tradeDate })
      });

      if (res.ok) {
        const data = await res.json();
        setTaskId(data.task_id);
        localStorage.setItem('hsa_last_task', JSON.stringify({ taskId: data.task_id, date: tradeDate }));
        addToast('success', '盘前筛选任务已成功拉起，正在后台并发计算...');
        startTaskPoller(data.task_id);
      } else {
        const err = await res.json();
        if (res.status === 409) {
          addToast('warn', '已有盘前任务正在运行中，请等待完成后再试。');
        } else {
          addToast('error', err.detail || '启动盘前筛选失败');
        }
        setIsRunning(false);
      }
    } catch (e) { console.error(e);
      addToast('error', '无法连接到后端 Web 服务，请检查服务是否运行。');
      setIsRunning(false);
    }
  };

  // 中断/取消任务
  const handleCancelTask = async () => {
    try {
      const res = await fetch(`${API_BASE}/tasks/${taskId}/cancel`, { method: 'POST' });
      if (res.ok) {
        addToast('success', '任务已中断');
      }
    } catch (e) { console.error(e);
      addToast('error', '操作暂停失败');
    }
  };

  const startTaskPoller = (tid) => {
    if (pollerRef.current) clearInterval(pollerRef.current);

    pollerRef.current = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/tasks/${tid}`);
        if (res.ok) {
          const data = await res.json();
          setProgress(data.progress);
          setLogs(data.logs || '');

          if (data.status === 'success') {
            clearInterval(pollerRef.current);
            setIsRunning(false);
            localStorage.removeItem('hsa_last_task');
            addToast('success', '✨ 盘前筛选全部计算完成，Top20 快照已成功存盘！');
            fetchDailyDashboard();
          } else if (['failed', 'cancelled', 'interrupted'].includes(data.status)) {
            clearInterval(pollerRef.current);
            setIsRunning(false);
            localStorage.removeItem('hsa_last_task');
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
          source: 'core_candidate',
          source_snapshot_id: stock.snapshot_id,
          reference_price: stock.reference_price,
          reference_price_source: stock.reference_price_source || 'close_price',
          reference_price_time: stock.reference_price_time || tradeDate,
          notes: `由盘前核心池条件化交易计划智能克隆。题材: ${stock.theme || '无'}`
        })
      });
      
      if (res.ok) {
        addToast('success', `个股 [${stock.name}] 已克隆到买入计划列表中！`);
        fetchBuyPlans();
      } else {
        const errData = await res.json().catch(() => ({}));
        addToast('error', `克隆失败：${errData.detail || res.statusText}`);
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
          source_snapshot_id: selectedStockForUpgrade.snapshot_id,
          reference_price: selectedStockForUpgrade.reference_price,
          reference_price_source: selectedStockForUpgrade.reference_price_source || 'close_price',
          reference_price_time: selectedStockForUpgrade.reference_price_time || tradeDate,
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
    setSellReason('');
    setSellDisciplineTag('manual_other');
    setSellNotes('');
    setSellFee('');
    setSellTax('');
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
      const body = {
        price: parseFloat(sellPrice),
        quantity: parseInt(sellQty),
        trade_time: sellDate,
        reason: sellReason || undefined,
        discipline_tag: sellDisciplineTag,
        notes: sellNotes || undefined,
        fee: parseFloat(sellFee) || 0,
        tax: parseFloat(sellTax) || 0,
      };
      const res = await fetch(`${API_BASE}/trading/positions/${selectedPosForSell.position_id}/sell`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });

      if (res.ok) {
        const data = await res.json();
        addToast('success', `平仓卖出确认成功！本次实现盈亏: ${data.realized_pnl.toFixed(2)} 元`);
        setShowSellDialog(false);
        fetchPositions();
        fetchDashboard();
        if (data.position_status === 'closed') {
          fetchReviewData(reviewWindow);
          fetchBacktestStats(backtestTimeFrame, backtestHorizon);
        }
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
          className={`tab-btn ${activeTab === 'decision' ? 'active' : ''}`}
          onClick={() => {
            setActiveTab('decision');
            fetchPremarketDecision(tradeDate);
          }}
        >
          🎯 盘前决策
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
          className={`tab-btn ${activeTab === 'dashboard' ? 'active' : ''}`}
          onClick={() => { setActiveTab('dashboard'); fetchDashboard(); }}
        >
          📊 持仓盯盘
        </button>
        <button
          className={`tab-btn ${activeTab === 'review' ? 'active' : ''}`}
          onClick={() => { setActiveTab('review'); fetchReviewData(reviewWindow); }}
        >
          📋 交易复盘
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
          <h2>📈 今日工作台</h2>
          {dailyDashboardLoading ? (
            <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-secondary)' }}>每日驾驶舱加载中...</div>
          ) : dailyDashboardError ? (
            <div style={{ padding: '40px', textAlign: 'center' }}>
              <div style={{ color: '#f87171', marginBottom: '12px' }}>每日驾驶舱加载失败</div>
              <div style={{ color: 'var(--text-secondary)', fontSize: '13px', marginBottom: '16px' }}>{dailyDashboardError}</div>
              <button className="sec-btn" onClick={fetchDailyDashboard}>重新加载</button>
            </div>
          ) : !dailyDashboard ? (
            <div style={{ padding: '40px', textAlign: 'center' }}>
              <button className="gold-btn" onClick={fetchDailyDashboard}>加载每日驾驶舱</button>
            </div>
          ) : (
            <>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
                <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
                  <button
                    className="gold-btn"
                    onClick={handleRunPremarket}
                    disabled={isRunning}
                  >
                    {isRunning ? '🚀 盘前计算中...' : '🎯 运行盘前筛选'}
                  </button>
                  {isRunning && (
                    <button className="sec-btn" onClick={handleCancelTask}>
                      🛑 中断
                    </button>
                  )}
                </div>
                <button className="sec-btn" onClick={fetchDailyDashboard} disabled={dailyDashboardLoading}>
                  🔄 {dailyDashboardLoading ? '加载中...' : '刷新'}
                </button>
              </div>
              {isRunning && (
                <div style={{ marginBottom: '16px', padding: '12px', background: 'rgba(255,165,0,0.08)', borderRadius: '8px', border: '1px solid rgba(255,165,0,0.2)', fontSize: '13px' }}>
                  <span style={{ color: 'var(--gold-primary)' }}>⏳ 盘前任务运行中: {progress}%</span>
                  {logs && (
                    <details style={{ marginTop: '8px' }}>
                      <summary style={{ color: 'var(--text-secondary)', cursor: 'pointer' }}>查看日志</summary>
                      <pre style={{ marginTop: '6px', fontSize: '11px', color: 'var(--text-secondary)', maxHeight: '120px', overflow: 'auto' }}>{logs}</pre>
                    </details>
                  )}
                </div>
              )}
              {/* 1. 状态条 */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '12px', fontSize: '13px', marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div><span style={{ color: 'var(--text-dark)' }}>交易日:</span> <strong>{dailyDashboard.trade_date}</strong></div>
                <div><span style={{ color: 'var(--text-dark)' }}>盘前:</span> <strong style={{ color: dailyDashboard.status_bar?.premarket_status === 'success' ? 'var(--green-primary)' : '#f87171' }}>{dailyDashboard.status_bar?.premarket_status || '--'}</strong></div>
                <div><span style={{ color: 'var(--text-dark)' }}>同步:</span> <strong style={{ color: dailyDashboard.status_bar?.sync_status === 'success' ? 'var(--green-primary)' : 'var(--text-secondary)' }}>{dailyDashboard.status_bar?.sync_status || '--'}</strong></div>
                <div><span style={{ color: 'var(--text-dark)' }}>持仓:</span> <strong style={{ color: 'var(--gold-primary)' }}>{dailyDashboard.status_bar?.open_position_count ?? 0}</strong></div>
                <div><span style={{ color: 'var(--text-dark)' }}>提醒:</span> <strong style={{ color: (dailyDashboard.status_bar?.unread_alert_count ?? 0) > 0 ? '#f87171' : 'var(--text-secondary)' }}>{dailyDashboard.status_bar?.unread_alert_count ?? 0}</strong></div>
                <div><span style={{ color: 'var(--text-dark)' }}>平仓:</span> <strong>{dailyDashboard.status_bar?.closed_today_count ?? 0}</strong></div>
              </div>
              {/* 2. 盘前推荐 */}
              <div style={{ marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>🔍 盘前推荐</div>
                <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '10px' }}>
                  核心 {dailyDashboard.premarket?.core_count ?? 0} / 备选 {dailyDashboard.premarket?.backup_count ?? 0} / 观察 {dailyDashboard.premarket?.watch_count ?? 0}
                  {dailyDashboard.premarket?.data_status === 'missing' && <span style={{ color: '#f87171' }}>（今日无成功盘前流程）</span>}
                </div>
                {(dailyDashboard.premarket?.top_core || []).map(item => (
                  <div key={item.snapshot_id || item.code} style={{ padding: '8px 12px', background: 'rgba(0,0,0,0.15)', borderRadius: '8px', marginBottom: '6px', fontSize: '13px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <div>
                        <strong style={{ color: 'var(--gold-primary)', marginRight: '8px' }}>{item.rank}. {item.name}</strong>
                        <span style={{ color: 'var(--text-dark)' }}>{item.code}</span>
                      </div>
                      <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
                        <span style={{ color: '#fff' }}>{item.score?.toFixed(1)}</span>
                        <span style={{ fontSize: '12px', color: item.has_confirmed_buy ? 'var(--green-primary)' : item.has_buy_plan ? 'var(--gold-primary)' : 'var(--text-secondary)' }}>
                          {item.has_confirmed_buy ? '已买入' : item.has_buy_plan ? '有计划' : '未计划'}
                        </span>
                      </div>
                    </div>
                    {item.dragon_type && item.dragon_type !== '暂无' && (
                      <div style={{ marginTop: '4px', display: 'flex', gap: '12px', fontSize: '11px', color: 'var(--text-secondary)' }}>
                        <span>🐉 <strong style={{ color: 'var(--gold-primary)' }}>{item.dragon_type}</strong> · {item.dragon_confidence}%</span>
                        {item.trade_plan_json && (() => { try { const p = JSON.parse(item.trade_plan_json); return <><span>进场 {p.entry?.price_zone_low}-{p.entry?.price_zone_high}</span><span>止盈 {p.take_profit?.target_low}</span><span style={{ color: '#f87171' }}>止损 {p.stop_loss?.hard_stop_price}</span></>; } catch { return null; } })()}
                      </div>
                    )}
                    {(!item.dragon_type || item.dragon_type === '暂无') && (
                      <div style={{ marginTop: '4px', fontSize: '11px', color: 'var(--text-dark)' }}>🐉 暂无</div>
                    )}
                  </div>
                ))}
              </div>
              {/* 3. 计划执行 */}
              <div style={{ marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>💼 买入计划</div>
                <div style={{ display: 'flex', gap: '20px', fontSize: '13px' }}>
                  <span>待确认 <strong style={{ color: 'var(--gold-primary)' }}>{dailyDashboard.plans?.planned_count ?? 0}</strong></span>
                  <span>已确认 <strong style={{ color: 'var(--green-primary)' }}>{dailyDashboard.plans?.confirmed_count ?? 0}</strong></span>
                  <span>已取消 <strong>{dailyDashboard.plans?.cancelled_count ?? 0}</strong></span>
                  <span>核心 <strong>{dailyDashboard.plans?.core_plan_count ?? 0}</strong></span>
                  <span>升级 <strong>{dailyDashboard.plans?.backup_plan_count ?? 0}</strong></span>
                </div>
              </div>
              {/* 4. 持仓风险 */}
              <div style={{ marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>⚠️ 持仓风险</div>
                <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '10px' }}>
                  open 持仓 {dailyDashboard.positions?.open_count ?? 0} / 未读提醒 {dailyDashboard.positions?.unread_alert_count ?? 0} / 风险项 <span style={{ color: (dailyDashboard.positions?.risk_count ?? 0) > 0 ? '#f87171' : 'var(--text-secondary)' }}>{dailyDashboard.positions?.risk_count ?? 0}</span>
                </div>
                {(dailyDashboard.positions?.items || []).slice(0, 5).map(pos => (
                  <div key={pos.position_id} style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 12px', background: 'rgba(0,0,0,0.15)', borderRadius: '8px', marginBottom: '6px', fontSize: '13px' }}>
                    <strong style={{ color: 'var(--gold-primary)' }}>{pos.name}</strong>
                    <span style={{ color: 'var(--text-dark)' }}>{pos.code}</span>
                    <span style={{ color: (pos.return_pct ?? 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>{(pos.return_pct ?? 0) >= 0 ? '+' : ''}{pos.return_pct?.toFixed(2)}%</span>
                    <span style={{ color: pos.latest_alert_type ? '#f87171' : 'var(--text-secondary)', fontSize: '12px' }}>{pos.latest_alert_type || '--'}</span>
                  </div>
                ))}
              </div>
              {/* 5. 今日卖出 */}
              <div style={{ marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>💰 今日卖出</div>
                <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>
                  平仓 {dailyDashboard.sells?.closed_today_count ?? 0} / 盈亏 <span style={{ color: (dailyDashboard.sells?.realized_pnl_today ?? 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>{(dailyDashboard.sells?.realized_pnl_today ?? 0) >= 0 ? '+' : ''}{dailyDashboard.sells?.realized_pnl_today}</span> / T+1 <span style={{ color: (dailyDashboard.sells?.t1_violation_count ?? 0) > 0 ? '#f87171' : 'var(--text-secondary)' }}>{dailyDashboard.sells?.t1_violation_count ?? 0}</span>
                </div>
              </div>
              {/* 6. 策略记忆 */}
              <div style={{ marginBottom: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>🧠 策略记忆</div>
                <div style={{ display: 'flex', gap: '20px', fontSize: '13px' }}>
                  <span>交易 <strong>{dailyDashboard.strategy_memory?.real_trade_summary?.closed_count ?? 0} 笔</strong></span>
                  <span>胜率 <strong style={{ color: ((dailyDashboard.strategy_memory?.real_trade_summary?.win_rate || 0) * 100) >= 50 ? 'var(--green-primary)' : '#f87171' }}>{((dailyDashboard.strategy_memory?.real_trade_summary?.win_rate || 0) * 100).toFixed(1)}%</strong></span>
                  <span>盈亏 <strong style={{ color: (dailyDashboard.strategy_memory?.real_trade_summary?.cumulative_pnl || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>{(dailyDashboard.strategy_memory?.real_trade_summary?.cumulative_pnl || 0) >= 0 ? '+' : ''}{dailyDashboard.strategy_memory?.real_trade_summary?.cumulative_pnl}</strong></span>
                  <span>状态 <strong>{dailyDashboard.strategy_memory?.data_status || '--'}</strong></span>
                </div>
              </div>
              {/* 7. 纪律与下一步 */}
              <div style={{ padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '8px' }}>📌 纪律与下一步</div>
                {(dailyDashboard.discipline?.items || []).length === 0 ? (
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>暂无纪律提醒</div>
                ) : (
                  dailyDashboard.discipline?.items.map((item, idx) => (
                    <div key={`${item.type}-${idx}`} style={{ color: '#f87171', fontSize: '13px', padding: '6px 12px', marginBottom: '6px', background: 'rgba(248,113,113,0.1)', borderRadius: '8px' }}>
                      ⚠️ {item.message}
                    </div>
                  ))
                )}
                {(dailyDashboard.next_actions || []).map((action, idx) => (
                  <div key={`${action.action_type}-${idx}`} style={{ fontSize: '13px', padding: '6px 12px', background: 'rgba(0,0,0,0.15)', borderRadius: '8px', marginTop: '6px' }}>
                    <span style={{ color: action.priority === 'high' ? '#f87171' : 'var(--gold-primary)', fontWeight: 'bold' }}>{action.priority === 'high' ? '高' : '中'}</span>{' '}
                    <span style={{ color: '#fff' }}>{action.title}</span>
                  </div>
                ))}
              </div>
              {/* 8. P7 盘后复盘 */}
              <div style={{ marginTop: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)' }}>📋 盘后复盘</div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                      className="gold-btn"
                      style={{ fontSize: '12px', padding: '6px 12px', height: '30px' }}
                      onClick={() => handleGeneratePostmarketReview(false)}
                      disabled={postmarketLoading}
                    >
                      {postmarketLoading ? '生成中...' : '生成盘后复盘'}
                    </button>
                    <button
                      className="sec-btn"
                      style={{ fontSize: '12px', padding: '6px 12px', height: '30px' }}
                      onClick={() => handleGeneratePostmarketReview(true)}
                      disabled={postmarketLoading}
                    >
                      重新生成
                    </button>
                    <button
                      className="sec-btn"
                      style={{ fontSize: '12px', padding: '6px 12px', height: '30px' }}
                      onClick={fetchPostmarketReview}
                      disabled={postmarketLoading}
                    >
                      刷新
                    </button>
                  </div>
                </div>
                {postmarketError && (
                  <div style={{ color: '#f87171', fontSize: '13px', marginBottom: '12px' }}>{postmarketError}</div>
                )}
                {postmarketReview?.review ? (
                  <div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: '10px', fontSize: '13px', marginBottom: '16px' }}>
                      <div><span style={{ color: 'var(--text-dark)' }}>候选总数:</span> <strong>{postmarketReview.review.summary?.total_candidates ?? 0}</strong></div>
                      <div><span style={{ color: 'var(--text-dark)' }}>待确认计划:</span> <strong style={{ color: (postmarketReview.review.summary?.planned_count ?? 0) > 0 ? 'var(--gold-primary)' : 'var(--text-secondary)' }}>{postmarketReview.review.summary?.planned_count ?? 0}</strong></div>
                      <div><span style={{ color: 'var(--text-dark)' }}>未读提醒:</span> <strong style={{ color: (postmarketReview.review.summary?.unread_alert_count ?? 0) > 0 ? '#f87171' : 'var(--text-secondary)' }}>{postmarketReview.review.summary?.unread_alert_count ?? 0}</strong></div>
                      <div><span style={{ color: 'var(--text-dark)' }}>今日卖出:</span> <strong>{postmarketReview.review.summary?.sell_trade_count ?? 0}</strong></div>
                      <div><span style={{ color: 'var(--text-dark)' }}>真实盈亏:</span> <strong style={{ color: (postmarketReview.review.summary?.realized_pnl_today ?? 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>{(postmarketReview.review.summary?.realized_pnl_today ?? 0) >= 0 ? '+' : ''}{postmarketReview.review.summary?.realized_pnl_today ?? 0}</strong></div>
                      <div><span style={{ color: 'var(--text-dark)' }}>T+1 风险:</span> <strong style={{ color: (postmarketReview.review.summary?.t1_violation_count ?? 0) > 0 ? '#f87171' : 'var(--text-secondary)' }}>{postmarketReview.review.summary?.t1_violation_count ?? 0}</strong></div>
                    </div>
                    <div style={{ fontSize: '13px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '6px' }}>纪律提醒</div>
                    {(postmarketReview.review.discipline || []).length === 0 ? (
                      <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '12px' }}>暂无</div>
                    ) : (
                      postmarketReview.review.discipline.map((item, idx) => (
                        <div key={`${item.type}-${idx}`} style={{ color: item.level === 'high' ? '#f87171' : item.level === 'medium' ? 'var(--gold-primary)' : 'var(--text-secondary)', fontSize: '13px', padding: '4px 10px', marginBottom: '4px', background: 'rgba(0,0,0,0.15)', borderRadius: '6px' }}>
                          [{item.level}] {item.message}
                        </div>
                      ))
                    )}
                    <div style={{ fontSize: '13px', fontWeight: 'bold', color: 'var(--text-secondary)', marginBottom: '6px', marginTop: '12px' }}>明日关注</div>
                    {(postmarketReview.review.next_day_focus || []).length === 0 ? (
                      <div style={{ fontSize: '13px', color: 'var(--text-secondary)', marginBottom: '12px' }}>暂无</div>
                    ) : (
                      postmarketReview.review.next_day_focus.map((item, idx) => (
                        <div key={`${item.focus_type}-${idx}`} style={{ fontSize: '13px', padding: '4px 10px', marginBottom: '4px', background: 'rgba(0,0,0,0.15)', borderRadius: '6px' }}>
                          <span style={{ color: item.priority === 'high' ? '#f87171' : 'var(--gold-primary)', fontWeight: 'bold' }}>{item.name || '系统'}</span>{' '}
                          <span style={{ color: 'var(--text-secondary)' }}>{item.reason}</span>
                        </div>
                      ))
                    )}
                    <details style={{ marginTop: '12px' }}>
                      <summary style={{ color: 'var(--text-secondary)', cursor: 'pointer', fontSize: '13px' }}>复盘正文 (Markdown)</summary>
                      <pre style={{ marginTop: '8px', fontSize: '12px', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap', lineHeight: '1.6', background: 'rgba(0,0,0,0.2)', padding: '12px', borderRadius: '8px', maxHeight: '300px', overflow: 'auto' }}>{postmarketReview.review.review_markdown}</pre>
                    </details>
                  </div>
                ) : (
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>尚未生成盘后复盘，点击上方按钮生成。</div>
                )}
              </div>
              {/* 9. P7.5 定时任务 */}
              <div style={{ marginTop: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)' }}>⏰ 定时任务</div>
                  <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                    <span style={{ fontSize: '12px', color: 'var(--text-dark)' }}>总开关</span>
                    <button
                      className={schedulerData?.enabled ? 'gold-btn' : 'sec-btn'}
                      style={{ fontSize: '12px', padding: '4px 12px', height: '28px' }}
                      onClick={() => handleSchedulerToggle(!schedulerData?.enabled)}
                    >
                      {schedulerData?.enabled ? '已启用' : '已停用'}
                    </button>
                    <button className="sec-btn" style={{ fontSize: '12px', padding: '4px 12px', height: '28px' }} onClick={fetchSchedulerJobs}>刷新</button>
                  </div>
                </div>
                {schedulerData?.jobs?.length > 0 ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                    {schedulerData.jobs.map(job => (
                      <div key={job.job_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 12px', background: 'rgba(0,0,0,0.15)', borderRadius: '8px', fontSize: '13px' }}>
                        <div style={{ flex: 1 }}>
                          <strong style={{ color: '#fff' }}>{job.job_name}</strong>
                          <span style={{ color: 'var(--text-dark)', marginLeft: '8px', fontSize: '12px' }}>{job.schedule_type === 'fixed_time' ? job.schedule_value : `每${job.schedule_value}分钟`}</span>
                        </div>
                        <div style={{ display: 'flex', gap: '12px', alignItems: 'center', color: 'var(--text-secondary)', fontSize: '12px' }}>
                          <span>下次: <strong style={{ color: job.next_run ? 'var(--gold-primary)' : 'var(--text-dark)' }}>{job.next_run || '--'}</strong></span>
                          <span>状态: <strong style={{ color: job.status === 'running' ? 'var(--gold-primary)' : job.status === 'failed' ? '#f87171' : 'var(--text-secondary)' }}>{job.status || 'idle'}</strong></span>
                          <span>上次: {job.last_run_at ? job.last_run_at.slice(11, 16) : '--'}</span>
                          <button
                            className={job.enabled ? 'gold-btn' : 'sec-btn'}
                            style={{ fontSize: '11px', padding: '2px 8px', height: '24px' }}
                            onClick={() => handleSchedulerJobToggle(job.job_id, !job.enabled)}
                          >
                            {job.enabled ? '停用' : '启用'}
                          </button>
                          <button
                            className="sec-btn"
                            style={{ fontSize: '11px', padding: '2px 8px', height: '24px' }}
                            onClick={() => handleSchedulerRunOnce(job.job_id)}
                          >
                            执行一次
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>暂无定时任务，点击刷新加载。</div>
                )}
              </div>
              {/* 10. P7.5 盘中雷达 */}
              <div style={{ marginTop: '20px', padding: '16px', background: 'rgba(255,255,255,0.03)', borderRadius: '12px', border: '1px solid var(--card-border)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                  <div style={{ fontSize: '14px', fontWeight: 'bold', color: 'var(--text-secondary)' }}>📡 盘中雷达</div>
                  <button className="sec-btn" style={{ fontSize: '12px', padding: '4px 12px', height: '28px' }} onClick={fetchIntradayRadar}>刷新</button>
                </div>
                {intradayCheckpoint ? (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: '12px', fontSize: '13px' }}>
                    <div>
                      <span style={{ color: 'var(--text-dark)' }}>检查时间: </span>
                      <strong style={{ color: 'var(--gold-primary)' }}>{intradayCheckpoint.time_label}</strong>
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-dark)' }}>Top20 候选: </span>
                      <strong>{(intradayCheckpoint.top20 || []).length} 只</strong>
                    </div>
                    <div>
                      <span style={{ color: 'var(--text-dark)' }}>数据状态: </span>
                      <strong style={{ color: intradayCheckpoint.data_status === 'unavailable' ? '#f87171' : 'var(--green-primary)' }}>{intradayCheckpoint.data_status}</strong>
                    </div>
                    {intradaySectorRadar?.data_status === 'unavailable' && (
                      <div style={{ color: '#f87171', fontSize: '12px' }}>板块资金流向暂不可用</div>
                    )}
                    {intradayNewsRadar?.analysis ? (
                      <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                        新闻: {intradayNewsRadar.analysis.valid_news} 条有效
                      </div>
                    ) : (
                      <div style={{ fontSize: '12px', color: 'var(--text-dark)' }}>新闻: 暂无</div>
                    )}
                  </div>
                ) : (
                  <div style={{ fontSize: '13px', color: 'var(--text-secondary)' }}>暂无盘中检查数据，等待调度触发或手动执行。</div>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* Tab: 盘前决策 (P-2 闭环) */}
      {activeTab === 'decision' && (
        <div className="glass-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h2>🎯 盘前决策与分层策略</h2>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              <input
                type="text"
                className="glow-input"
                style={{ width: '130px', height: '34px' }}
                value={tradeDate}
                onChange={(e) => setTradeDate(e.target.value)}
                placeholder="YYYYMMDD"
              />
              <button
                className="sec-btn"
                onClick={() => fetchPremarketDecision(tradeDate)}
                disabled={isLoadingDecision}
              >
                {isLoadingDecision ? '加载中...' : '🔄 刷新决策'}
              </button>
            </div>
          </div>

          {isLoadingDecision && !decisionData ? (
            <div style={{ padding: '40px', textAlign: 'center' }}>
              <span style={{ color: 'var(--text-secondary)' }}>正在加载盘前决策数据...</span>
            </div>
          ) : !decisionData || decisionData.status === 'error' ? (
            <div style={{ padding: '50px', textAlign: 'center', background: 'rgba(239,68,68,0.06)', border: '1px solid rgba(239,68,68,0.2)', borderRadius: '14px' }}>
              <div style={{ color: '#f87171', fontSize: '15px', marginBottom: '8px' }}>
                ❌ 盘前决策数据加载失败
              </div>
              <span style={{ color: 'var(--text-dark)', fontSize: '13px' }}>
                {decisionData?.message || '后端聚合异常，请检查数据库状态或运行盘前工作流后再试。'}
              </span>
            </div>
          ) : !decisionData || decisionData.status === 'no_success_run' ? (
            <div style={{ padding: '50px', textAlign: 'center', background: 'rgba(0,0,0,0.12)', borderRadius: '14px' }}>
              <span style={{ color: 'var(--text-dark)', fontSize: '15px' }}>
                {decisionData?.status === 'no_success_run'
                  ? '💡 该日期暂无成功执行的盘前工作流，请先在工作台运行盘前筛选。'
                  : '💡 无盘前决策数据。'}
              </span>
            </div>
          ) : (
            <>
              {/* 运行信息摘要 + 决策摘要区 */}
              {(() => {
                let structuredData = null;
                try {
                  structuredData = decisionData.report?.structured_data_json
                    ? JSON.parse(decisionData.report.structured_data_json)
                    : null;
                } catch { /* ignore parse errors */ }

                return (
                  <div style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid var(--card-border)', borderRadius: '12px', padding: '16px', marginBottom: '24px' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: structuredData ? '12px' : '0', fontSize: '14px' }}>
                      <div>
                        <span style={{ color: 'var(--text-secondary)' }}>工作流: </span>
                        <strong style={{ color: 'var(--gold-primary)', fontFamily: 'var(--font-mono)' }}>{decisionData.run?.run_id}</strong>
                        <span style={{ marginLeft: '16px', color: 'var(--text-secondary)' }}>数据质量: </span>
                        <span className="status-badge" style={{ background: ['high', 'normal'].includes(decisionData.run?.data_quality) ? 'rgba(34,197,94,0.15)' : 'rgba(239,68,68,0.15)' }}>
                          {decisionData.run?.data_quality || 'unknown'}
                        </span>
                      </div>
                      <button
                        className="gold-btn"
                        style={{ fontSize: '13px', padding: '8px 16px' }}
                        onClick={handleRunAIReview}
                        disabled={isRunningAIReview}
                      >
                        {isRunningAIReview ? '🤖 AI 评审中...' : '🤖 启动 AI 盘前复核'}
                      </button>
                    </div>
                    {structuredData && (
                      <div style={{ borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: '10px', display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '12px', fontSize: '12px' }}>
                        <div><span style={{ color: 'var(--text-secondary)' }}>市场状态: </span><strong style={{ color: '#fff' }}>{structuredData.market_context?.market_permission || '--'}</strong></div>
                        <div><span style={{ color: 'var(--text-secondary)' }}>主线: </span><strong style={{ color: '#fff' }}>{structuredData.cycle || '--'}</strong></div>
                        <div><span style={{ color: 'var(--text-secondary)' }}>防守模式: </span><strong style={{ color: structuredData.defense_mode ? '#f87171' : 'var(--green-primary)' }}>{structuredData.defense_mode ? '防守' : '进攻'}</strong></div>
                        <div><span style={{ color: 'var(--text-secondary)' }}>数据质量: </span><strong style={{ color: structuredData.global_data_quality?.status === 'high' ? 'var(--green-primary)' : '#f59e0b' }}>{structuredData.global_data_quality?.status || '--'}</strong></div>
                        <div><span style={{ color: 'var(--text-secondary)' }}>已有计划: </span><strong style={{ color: 'var(--gold-primary)' }}>{(decisionData.buy_plan_index || []).length} 个</strong></div>
                      </div>
                    )}
                    {structuredData?.late_warning && (
                      <div style={{ marginTop: '12px', background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)', borderRadius: '8px', padding: '12px 16px', display: 'flex', alignItems: 'flex-start', gap: '8px' }}>
                        <span style={{ fontSize: '16px', flexShrink: 0 }}>🚨</span>
                        <div>
                          <div style={{ color: '#f87171', fontWeight: 'bold', fontSize: '13px', marginBottom: '4px' }}>
                            {structuredData.mode === 'post_market_replay' ? '盘后回放模式' : '执行警告'}
                          </div>
                          <div style={{ color: '#fca5a5', fontSize: '13px', lineHeight: '1.5' }}>
                            {structuredData.late_warning}
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })()}

              {/* AI 评审结果 */}
              {(() => {
                if (decisionData.ai_review) {
                  return (
                    <div style={{ background: 'rgba(255,165,0,0.05)', border: '1px solid rgba(255,165,0,0.2)', borderRadius: '12px', padding: '20px', marginBottom: '24px' }}>
                      <h3 style={{ color: 'var(--gold-primary)', margin: '0 0 12px 0' }}>🤖 AI 盘前复核意见</h3>
                      <div style={{ fontSize: '14px', color: '#fff', lineHeight: '1.7', whiteSpace: 'pre-wrap' }}>
                        {decisionData.ai_review.content_markdown}
                      </div>
                      {decisionData.ai_review.risk_summary && (
                        <div style={{ marginTop: '12px', color: '#f87171', fontSize: '13px' }}>
                          ⚠️ 风险摘要: {decisionData.ai_review.risk_summary}
                        </div>
                      )}
                    </div>
                  );
                }
                if (aiReviewStatus === 'not_configured') {
                  return (
                    <div style={{ background: 'rgba(239,68,68,0.05)', border: '1px solid rgba(239,68,68,0.2)', borderRadius: '12px', padding: '20px', marginBottom: '24px', textAlign: 'center', fontSize: '14px', color: '#f87171' }}>
                      ❌ 未配置大模型服务，请在 <strong>系统设置</strong> 中配置 LLM API 地址、密钥和模型名称。
                    </div>
                  );
                }
                if (aiReviewStatus === 'failed') {
                  return (
                    <div style={{ background: 'rgba(239,68,68,0.05)', border: '1px solid rgba(239,68,68,0.15)', borderRadius: '12px', padding: '20px', marginBottom: '24px', textAlign: 'center', fontSize: '14px', color: '#f87171' }}>
                      AI 评审执行失败，请检查大模型配置或网络连接后重试。
                    </div>
                  );
                }
                if (aiReviewStatus === 'loading') {
                  return (
                    <div style={{ background: 'rgba(0,0,0,0.08)', border: '1px dashed var(--card-border)', borderRadius: '12px', padding: '20px', marginBottom: '24px', textAlign: 'center', fontSize: '14px', color: 'var(--gold-primary)' }}>
                      🤖 正在调用大模型进行盘前复核，请稍候...
                    </div>
                  );
                }
                return (
                  <div style={{ background: 'rgba(0,0,0,0.1)', border: '1px dashed var(--card-border)', borderRadius: '12px', padding: '20px', marginBottom: '24px', textAlign: 'center', fontSize: '13px', color: 'var(--text-dark)' }}>
                    点击上方按钮启动大模型对 Top20 预测进行专业策略复核。
                  </div>
                );
              })()}

              {/* 分层候选区 */}
              <SectionCandidates
                title="🥇 核心交易池 (Top 1-3)"
                color="var(--gold-primary)"
                candidates={decisionData.candidates.core_1_3}
                onCloneToPlan={handleCloneToPlan}
                onUpgrade={handleCloneToPlan}
              />
              <SectionCandidates
                title="🥈 备选观察池 (Top 4-10)"
                color="#f59e0b"
                candidates={decisionData.candidates.backup_4_10}
                onCloneToPlan={handleCloneToPlan}
                onUpgrade={handleCloneToPlan}
              />
              <SectionCandidates
                title="🥉 扩展观察池 (Top 11-20)"
                color="var(--text-dark)"
                candidates={decisionData.candidates.watch_11_20}
                onCloneToPlan={handleCloneToPlan}
                onUpgrade={handleCloneToPlan}
              />

              {/* 原报告正文折叠区 */}
              <details style={{ marginTop: '24px', background: 'rgba(0,0,0,0.08)', borderRadius: '12px', padding: '16px' }}>
                <summary style={{ cursor: 'pointer', fontSize: '15px', fontWeight: 'bold', color: 'var(--gold-primary)' }}>
                  📄 原始盘前报告正文 (Markdown)
                </summary>
                {decisionData.report?.content_markdown ? (
                  <pre style={{ marginTop: '12px', fontSize: '12px', color: 'var(--text-secondary)', whiteSpace: 'pre-wrap', background: 'rgba(0,0,0,0.2)', padding: '16px', borderRadius: '8px', maxHeight: '400px', overflow: 'auto' }}>
                    {decisionData.report.content_markdown}
                  </pre>
                ) : (
                  <div style={{ marginTop: '12px', padding: '16px', textAlign: 'center', color: 'var(--text-dark)', fontSize: '13px', background: 'rgba(0,0,0,0.1)', borderRadius: '8px' }}>
                    报告正文缺失 — 数据库未写入正文内容，可能为工作流数据缺口。
                  </div>
                )}
              </details>
            </>
          )}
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

              {token === '******' && (
                <div style={{ marginTop: '8px', fontSize: '12px', color: 'var(--gold-primary)', background: 'rgba(255,165,0,0.08)', padding: '6px 10px', borderRadius: '6px' }}>
                  Token 已保存，显示为 ****** 属安全脱敏，功能正常。
                </div>
              )}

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
              <h3>🤖 大模型 AI 审批评分配置</h3>

              <div className="input-group">
                <span className="input-label">LLM Provider (如 openai / deepseek)</span>
                <input
                  type="text"
                  className="glow-input"
                  value={llmProvider}
                  onChange={(e) => setLlmProvider(e.target.value)}
                  placeholder="openai"
                />
              </div>

              <div className="input-group" style={{ marginTop: '8px' }}>
                <span className="input-label">API Base URL</span>
                <input
                  type="text"
                  className="glow-input"
                  value={llmApiBase}
                  onChange={(e) => setLlmApiBase(e.target.value)}
                  placeholder="https://api.openai.com/v1"
                />
              </div>

              <div className="input-group" style={{ marginTop: '8px' }}>
                <span className="input-label">API Key</span>
                <input
                  type="password"
                  className="glow-input"
                  value={llmApiKey}
                  onChange={(e) => setLlmApiKey(e.target.value)}
                  placeholder="sk-..."
                />
              </div>

              <div className="input-group" style={{ marginTop: '8px' }}>
                <span className="input-label">模型名称</span>
                <input
                  type="text"
                  className="glow-input"
                  value={llmModel}
                  onChange={(e) => setLlmModel(e.target.value)}
                  placeholder="gpt-4o"
                />
              </div>

              <div style={{ background: 'rgba(255,255,255,0.03)', padding: '12px', borderRadius: '10px', border: '1px dashed var(--card-border)', fontSize: '12px', color: 'var(--text-secondary)', marginTop: '10px' }}>
                API Key 保存后仅显示脱敏值 ******。未配置时 AI 盘前复核功能不可用。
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
                在 Windows 10/11 本地单用户环境下，若本地 toast 通知环境或 Python `winrt` 包加载出错，系统会自动静默降级为"网页端声音与气泡弹窗"，绝不卡死盯盘主线程。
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

      {/* Tab 4: 策略记忆回测中心 (P4) */}
      {activeTab === 'backtest' && (
        <div className="glass-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h2>📊 策略记忆前向表现统计</h2>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
              <span className="input-label" style={{ margin: 0 }}>时间窗口</span>
              <select
                className="glow-input"
                style={{ width: '120px', padding: '6px', height: '36px' }}
                value={backtestTimeFrame}
                onChange={(e) => { setBacktestTimeFrame(e.target.value); fetchBacktestStats(e.target.value, backtestHorizon); }}
              >
                <option value="1w">近 1 周</option>
                <option value="1m">近 1 月</option>
                <option value="1y">近 1 年</option>
                <option value="all">全部历史</option>
              </select>

              <span className="input-label" style={{ margin: '0 0 0 8px' }}>前向周期</span>
              <div style={{ display: 'flex', gap: '4px' }}>
                {[1, 3, 5, 10, 20].map(h => (
                  <button key={h} className={backtestHorizon === h ? 'gold-btn' : 'sec-btn'}
                    style={{ fontSize: '12px', padding: '6px 10px', height: '36px', minWidth: '36px' }}
                    onClick={() => { setBacktestHorizon(h); fetchBacktestStats(backtestTimeFrame, h); }}
                  >
                    {h}日
                  </button>
                ))}
              </div>

              <button
                className="gold-btn"
                style={{ fontSize: '13px', padding: '8px 16px', height: '36px' }}
                onClick={handleRecomputeBacktest}
                disabled={isRecomputingBacktest}
              >
                {isRecomputingBacktest ? '⚙️ 更新中...' : '🔄 一键重算'}
              </button>
            </div>
          </div>

          <p style={{ fontSize: '13.5px', color: 'var(--text-secondary)', marginBottom: '24px', lineHeight: '1.6', textAlign: 'left' }}>
            💡 <strong>策略记忆归因防污染机制 (v3修订)：</strong>系统定期将历史盘前 Top5 快照在未来 N 日的收益率进行回测。若快照日期距离当前最大行情日不足 N 日，该周期自动设为 <code>pending</code> 并<strong>物理排除在统计范围外</strong>，严禁将 pending 项计为 0 收益或失败，杜绝胜率数据污染。
          </p>

          {/* 综合指标卡片 */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '16px', marginBottom: '30px' }}>
            <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
              <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>样本总数</div>
              <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#fff' }}>
                {backtestStats?.summary?.sample_count ?? 0}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                成功结转: {backtestStats?.summary?.success_count ?? 0}
              </div>
            </div>
            <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
              <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>胜率 (止盈5%)</div>
              <div style={{ fontSize: '32px', fontWeight: 'bold', color: (backtestStats?.summary?.win_rate_profit_5 ?? 0) >= 0.5 ? 'var(--green-primary)' : '#f87171' }}>
                {((backtestStats?.summary?.win_rate_profit_5 ?? 0) * 100).toFixed(1)}%
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                止盈3%: {((backtestStats?.summary?.win_rate_profit_3 ?? 0) * 100).toFixed(1)}%
              </div>
            </div>
            <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
              <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>平均收盘收益</div>
              <div style={{ fontSize: '32px', fontWeight: 'bold', color: (backtestStats?.summary?.avg_close_return_pct ?? 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                {(backtestStats?.summary?.avg_close_return_pct ?? 0) >= 0 ? '+' : ''}{(backtestStats?.summary?.avg_close_return_pct ?? 0).toFixed(2)}%
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                最大回撤: {(backtestStats?.summary?.avg_max_drawdown_pct ?? 0).toFixed(2)}%
              </div>
            </div>
            <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
              <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>平均最大收益</div>
              <div style={{ fontSize: '32px', fontWeight: 'bold', color: (backtestStats?.summary?.avg_max_return_pct ?? 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                {(backtestStats?.summary?.avg_max_return_pct ?? 0) >= 0 ? '+' : ''}{(backtestStats?.summary?.avg_max_return_pct ?? 0).toFixed(2)}%
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                止损率: {((backtestStats?.summary?.stop_rate_3 ?? 0) * 100).toFixed(1)}%
              </div>
            </div>
            <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
              <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>时间窗口</div>
              <div style={{ fontSize: '24px', fontWeight: 'bold', color: 'var(--gold-primary)' }}>
                {backtestStats?.window ?? '--'}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>
                前向 {backtestStats?.horizon_days ?? '--'} 日
              </div>
            </div>
          </div>

          {/* 分组归因明细表 */}
          <h3 style={{ marginBottom: '12px' }}>🔍 分组前向表现归因</h3>
          <div style={{ background: 'rgba(0,0,0,0.15)', borderRadius: '12px', border: '1px solid var(--card-border)', overflow: 'hidden' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
              <thead>
                <tr style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--card-border)', color: 'var(--text-secondary)' }}>
                  <th style={{ padding: '12px 16px' }}>分组</th>
                  <th style={{ padding: '12px 16px' }}>值</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>样本数</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>胜率 3%</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>胜率 5%</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>平均收益</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>最大回撤</th>
                  <th style={{ padding: '12px 16px', textAlign: 'right' }}>止损率 3%</th>
                </tr>
              </thead>
              <tbody>
                {!backtestStats?.groups || backtestStats.groups.length === 0 ? (
                  <tr>
                    <td colSpan="8" style={{ padding: '30px', textAlign: 'center', color: 'var(--text-dark)' }}>
                      暂无分组归因数据，请先执行「一键重算」。
                    </td>
                  </tr>
                ) : (
                  backtestStats.groups.map((item, idx) => (
                    <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', color: '#fff' }}>
                      <td style={{ padding: '12px 16px', fontWeight: 'bold', color: 'var(--gold-primary)' }}>{item.group_type}</td>
                      <td style={{ padding: '12px 16px', fontFamily: 'var(--font-mono)', fontSize: '12px' }}>{item.group_value}</td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', color: 'var(--text-secondary)' }}>{item.sample_count}</td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (item.win_rate_profit_3 || 0) >= 0.5 ? 'var(--green-primary)' : '#f87171' }}>
                        {((item.win_rate_profit_3 || 0) * 100).toFixed(1)}%
                      </td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (item.win_rate_profit_5 || 0) >= 0.5 ? 'var(--green-primary)' : '#f87171' }}>
                        {((item.win_rate_profit_5 || 0) * 100).toFixed(1)}%
                      </td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (item.avg_close_return_pct || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                        {(item.avg_close_return_pct || 0) >= 0 ? '+' : ''}{(item.avg_close_return_pct || 0).toFixed(2)}%
                      </td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', color: '#f87171' }}>
                        {(item.avg_max_drawdown_pct || 0).toFixed(2)}%
                      </td>
                      <td style={{ padding: '12px 16px', textAlign: 'right', color: (item.stop_rate_3 || 0) > 0.1 ? '#f87171' : 'var(--text-secondary)' }}>
                        {((item.stop_rate_3 || 0) * 100).toFixed(1)}%
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* 真实交易统计 */}
          {backtestStats?.real_trade_summary && (
            <>
              <h3 style={{ marginTop: '36px', marginBottom: '12px' }}>📈 真实交易统计</h3>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: '16px', marginBottom: '24px' }}>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>已平仓总数</div>
                  <div style={{ fontSize: '28px', fontWeight: 'bold', color: '#fff' }}>{backtestStats.real_trade_summary.closed_count}</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>胜 {backtestStats.real_trade_summary.win_count} / 负 {backtestStats.real_trade_summary.loss_count}</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>胜率</div>
                  <div style={{ fontSize: '28px', fontWeight: 'bold', color: (backtestStats.real_trade_summary.win_rate || 0) >= 0.5 ? 'var(--green-primary)' : '#f87171' }}>
                    {((backtestStats.real_trade_summary.win_rate || 0) * 100).toFixed(1)}%
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>平均收益 {backtestStats.real_trade_summary.avg_return_pct}%</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>累计盈亏</div>
                  <div style={{ fontSize: '28px', fontWeight: 'bold', color: (backtestStats.real_trade_summary.cumulative_pnl || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                    {(backtestStats.real_trade_summary.cumulative_pnl || 0) >= 0 ? '+' : ''}{backtestStats.real_trade_summary.cumulative_pnl}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>元</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>平均持仓天数</div>
                  <div style={{ fontSize: '28px', fontWeight: 'bold', color: '#fff' }}>{backtestStats.real_trade_summary.avg_holding_days}</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>天</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>时间窗口</div>
                  <div style={{ fontSize: '24px', fontWeight: 'bold', color: 'var(--gold-primary)' }}>{backtestStats.window}</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>真实交易</div>
                </div>
              </div>

              {backtestStats?.real_trade_groups?.length > 0 && (
                <>
                  <h4 style={{ marginBottom: '8px', color: 'var(--text-secondary)' }}>按候选层分组</h4>
                  <div style={{ background: 'rgba(0,0,0,0.15)', borderRadius: '12px', border: '1px solid var(--card-border)', overflow: 'hidden', marginBottom: '24px' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
                      <thead>
                        <tr style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--card-border)', color: 'var(--text-secondary)' }}>
                          <th style={{ padding: '12px 16px' }}>候选层</th>
                          <th style={{ padding: '12px 16px', textAlign: 'right' }}>平仓数</th>
                          <th style={{ padding: '12px 16px', textAlign: 'right' }}>胜</th>
                          <th style={{ padding: '12px 16px', textAlign: 'right' }}>平均收益率</th>
                          <th style={{ padding: '12px 16px', textAlign: 'right' }}>累计盈亏</th>
                        </tr>
                      </thead>
                      <tbody>
                        {backtestStats.real_trade_groups.map((g, idx) => (
                          <tr key={idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', color: '#fff' }}>
                            <td style={{ padding: '12px 16px', fontWeight: 'bold', color: 'var(--gold-primary)' }}>{g.group_key}</td>
                            <td style={{ padding: '12px 16px', textAlign: 'right' }}>{g.closed_count}</td>
                            <td style={{ padding: '12px 16px', textAlign: 'right', color: (g.win_count || 0) > 0 ? 'var(--green-primary)' : 'var(--text-secondary)' }}>{g.win_count}</td>
                            <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (g.avg_return_pct || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                              {(g.avg_return_pct || 0) >= 0 ? '+' : ''}{(g.avg_return_pct || 0).toFixed(2)}%
                            </td>
                            <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (g.cumulative_pnl || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                              {(g.cumulative_pnl || 0) >= 0 ? '+' : ''}{(g.cumulative_pnl || 0).toFixed(2)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </>
          )}

          {/* 数据状态与生成时间 */}
          {backtestStats && (
            <div style={{ marginTop: '20px', fontSize: '12px', color: 'var(--text-dark)', textAlign: 'right' }}>
              数据状态: {backtestStats.data_status} · 生成时间: {backtestStats.generated_at}
            </div>
          )}
        </div>
      )}

      {/* Tab: 持仓盯盘仪表盘 */}
      {activeTab === 'dashboard' && (
        <div className="glass-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h2>📊 持仓盯盘仪表盘</h2>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              <button
                className="sec-btn"
                onClick={() => fetchDashboard()}
                disabled={isLoadingDashboard}
              >
                🔄 {isLoadingDashboard ? '加载中...' : '刷新'}
              </button>
              <button
                className="gold-btn"
                onClick={handleRunMonitorOnce}
                disabled={isRunningMonitor}
              >
                {isRunningMonitor ? '⏳ 盯盘执行中...' : '🚀 执行盯盘'}
              </button>
            </div>
          </div>

          {/* 上次盯盘结果 */}
          {lastMonitorResult && (
            <div style={{
              background: lastMonitorResult.data_status === 'degraded'
                ? 'rgba(239,68,68,0.08)' : 'rgba(16,185,129,0.08)',
              border: `1px solid ${lastMonitorResult.data_status === 'degraded' ? 'rgba(239,68,68,0.3)' : 'rgba(16,185,129,0.3)'}`,
              borderRadius: '12px', padding: '14px 20px', marginBottom: '20px',
              display: 'flex', gap: '24px', alignItems: 'center', fontSize: '14px'
            }}>
              <span style={{ fontWeight: 'bold' }}>
                {lastMonitorResult.data_status === 'degraded' ? '⚠️ 降级' : '✅ 正常'}
              </span>
              <span>检查 <strong>{lastMonitorResult.positions_checked}</strong> 个持仓</span>
              <span>创建 <strong>{lastMonitorResult.alerts_created}</strong> 个提醒</span>
              {lastMonitorResult.errors?.length > 0 && (
                <span style={{ color: '#f87171' }}>错误: {lastMonitorResult.errors.join('; ')}</span>
              )}
            </div>
          )}

          {/* 持仓列表 */}
          {isLoadingDashboard && !dashboardData ? (
            <div style={{ padding: '40px', textAlign: 'center', color: 'var(--text-secondary)' }}>
              加载持仓数据...
            </div>
          ) : !dashboardData || dashboardData.total_count === 0 ? (
            <div style={{ padding: '40px', textAlign: 'center', background: 'rgba(0,0,0,0.1)', borderRadius: '12px' }}>
              <span style={{ color: 'var(--text-dark)', fontSize: '14px' }}>
                💡 暂无持仓记录，成交买入后将展示在这里。
              </span>
            </div>
          ) : (
            <div className="ledger-list" style={{ maxHeight: 'none', overflow: 'visible' }}>
              {dashboardData.positions.map((pos) => (
                <div key={pos.position_id} className="ledger-item" style={{
                  borderLeft: `4px solid ${pos.return_pct >= 0 ? 'var(--green-primary)' : '#f87171'}`
                }}>
                  {/* 头部：名称 + 状态 */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: '10px' }}>
                    <div>
                      <strong style={{ fontSize: '17px', color: '#fff' }}>{pos.name}</strong>
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-dark)', marginLeft: '8px' }}>{pos.code}</span>
                      <span className="status-badge" style={{ marginLeft: '10px', fontSize: '11px' }}>{pos.status}</span>
                    </div>
                    <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                      {pos.latest_alert_type && (
                        <span className="status-badge" style={{
                          background: pos.latest_alert_type === 'stop_loss' ? 'var(--red-bg)' : 'var(--gold-bg)',
                          borderColor: pos.latest_alert_type === 'stop_loss' ? 'rgba(239,68,68,0.3)' : 'var(--gold-border)',
                          fontSize: '11px'
                        }}>
                          {pos.latest_alert_type === 'stop_loss' ? '🔴' : pos.latest_alert_type === 'take_profit' ? '🟢' : '🟡'}
                          {pos.latest_alert_type}
                        </span>
                      )}
                      {pos.unread_alert_count > 0 && (
                        <span className="status-badge" style={{ background: 'var(--red-bg)', border: '1px solid rgba(239,68,68,0.3)', color: '#f87171', fontSize: '11px' }}>
                          🛎️ {pos.unread_alert_count}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* 价格与盈亏信息 */}
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '12px', marginBottom: '12px' }}>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>成本价</div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '15px', color: '#fff' }}>
                        {pos.cost_price?.toFixed(2)}
                      </div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>最新价</div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '15px', color: '#fff' }}>
                        {pos.current_price?.toFixed(2)}
                      </div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>持仓市值</div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '15px', color: '#fff' }}>
                        {pos.current_value?.toFixed(0)}
                      </div>
                    </div>
                    <div>
                      <div style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>浮动盈亏</div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontSize: '15px', fontWeight: 'bold', color: pos.unrealized_pnl >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                        {pos.unrealized_pnl >= 0 ? '+' : ''}{pos.unrealized_pnl?.toFixed(0)} / {pos.return_pct?.toFixed(1)}%
                      </div>
                    </div>
                  </div>

                  {/* 离场策略配置 */}
                  <div style={{
                    background: 'rgba(0,0,0,0.15)', borderRadius: '8px', padding: '10px 14px',
                    display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px'
                  }}>
                    <div style={{ display: 'flex', gap: '16px', fontSize: '12px' }}>
                      <span>
                        止损: <strong style={{ color: '#f87171' }}>
                          {pos.stop_loss_pct != null ? `${pos.stop_loss_pct}%` : '--'}
                        </strong>
                      </span>
                      <span>
                        止盈: <strong style={{ color: 'var(--green-primary)' }}>
                          {pos.target_profit_pct != null ? `${pos.target_profit_pct}%` : '--'}
                        </strong>
                      </span>
                      <span>
                        移动止盈: <strong style={{ color: 'var(--gold-primary)' }}>
                          {pos.trailing_trigger_pct != null
                            ? `${pos.trailing_trigger_pct}% / ${pos.trailing_drawdown_pct}%`
                            : '--'}
                        </strong>
                      </span>
                      {pos.is_trailing_active === 1 && (
                        <span className="status-badge" style={{ fontSize: '10px', padding: '2px 6px' }}>
                          🏃 移动止盈中 (最高: {pos.highest_profit_pct?.toFixed(1)}%)
                        </span>
                      )}
                    </div>
                    <button
                      className="sec-btn"
                      style={{ fontSize: '12px', padding: '4px 10px' }}
                      onClick={() => openExitStrategyDialog(pos)}
                    >
                      ⚙️ 编辑
                    </button>
                  </div>

                  {/* 最新提醒 */}
                  {pos.latest_alert_message && (
                    <div style={{
                      background: pos.latest_alert_type === 'stop_loss'
                        ? 'rgba(239,68,68,0.08)' : pos.latest_alert_type === 'take_profit'
                        ? 'rgba(16,185,129,0.08)' : 'rgba(223,176,108,0.08)',
                      borderLeft: `3px solid ${pos.latest_alert_type === 'stop_loss' ? '#f87171' : pos.latest_alert_type === 'take_profit' ? 'var(--green-primary)' : 'var(--gold-primary)'}`,
                      borderRadius: '6px', padding: '8px 12px', fontSize: '12px', color: 'var(--text-secondary)'
                    }}>
                      <strong>最新提醒:</strong> {pos.latest_alert_message}
                      {pos.latest_alert_time && <span style={{ marginLeft: '12px', color: 'var(--text-dark)' }}>于 {pos.latest_alert_time}</span>}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Tab: 交易复盘 */}
      {activeTab === 'review' && (
        <div className="glass-panel">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
            <h2>📋 真实交易复盘</h2>
            <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
              <span className="input-label" style={{ margin: 0 }}>时间窗口</span>
              <select
                className="glow-input"
                style={{ width: '120px', padding: '6px', height: '36px' }}
                value={reviewWindow}
                onChange={(e) => { setReviewWindow(e.target.value); fetchReviewData(e.target.value); }}
              >
                <option value="1w">近 1 周</option>
                <option value="1m">近 1 月</option>
                <option value="1y">近 1 年</option>
                <option value="all">全部历史</option>
              </select>
              <button className="sec-btn" onClick={() => fetchReviewData(reviewWindow)}>
                🔄 刷新
              </button>
            </div>
          </div>

          {!reviewData ? (
            <div style={{ padding: '50px', textAlign: 'center', background: 'rgba(0,0,0,0.1)', borderRadius: '14px' }}>
              <span style={{ color: 'var(--text-dark)', fontSize: '15px' }}>
                💡 暂无交易复盘数据，完成平仓操作后将展示在这里。
              </span>
            </div>
          ) : (
            <>
              {/* 汇总指标卡片 */}
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '16px', marginBottom: '30px' }}>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>已平仓总数</div>
                  <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#fff' }}>{reviewData.summary.closed_count}</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>胜 {reviewData.summary.win_count} / 负 {reviewData.summary.loss_count}</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>胜率</div>
                  <div style={{ fontSize: '32px', fontWeight: 'bold', color: (reviewData.summary.win_rate || 0) >= 0.5 ? 'var(--green-primary)' : '#f87171' }}>
                    {((reviewData.summary.win_rate || 0) * 100).toFixed(1)}%
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>平均收益 {(reviewData.summary.avg_return_pct || 0).toFixed(1)}%</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>累计盈亏</div>
                  <div style={{ fontSize: '32px', fontWeight: 'bold', color: (reviewData.summary.cumulative_realized_pnl || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                    {(reviewData.summary.cumulative_realized_pnl || 0) >= 0 ? '+' : ''}{reviewData.summary.cumulative_realized_pnl?.toFixed(0)}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>元</div>
                </div>
                <div className="stock-card" style={{ background: 'rgba(255,255,255,0.03)', padding: '20px', border: '1px solid var(--card-border)', textAlign: 'center', minHeight: 'auto' }}>
                  <div style={{ color: 'var(--text-secondary)', fontSize: '12px', marginBottom: '4px' }}>平均持仓天数</div>
                  <div style={{ fontSize: '32px', fontWeight: 'bold', color: '#fff' }}>{reviewData.summary.avg_holding_days}</div>
                  <div style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>时间窗口: {reviewData.window}</div>
                </div>
              </div>

              {/* 已平仓明细表 */}
              <h3 style={{ marginBottom: '12px' }}>📄 已平仓明细</h3>
              <div style={{ background: 'rgba(0,0,0,0.15)', borderRadius: '12px', border: '1px solid var(--card-border)', overflow: 'hidden' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '13px', textAlign: 'left' }}>
                  <thead>
                    <tr style={{ background: 'rgba(255,255,255,0.02)', borderBottom: '1px solid var(--card-border)', color: 'var(--text-secondary)' }}>
                      <th style={{ padding: '12px 16px' }}>名称</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>实现盈亏</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>收益率</th>
                      <th style={{ padding: '12px 16px', textAlign: 'right' }}>持仓天数</th>
                      <th style={{ padding: '12px 16px' }}>原因</th>
                      <th style={{ padding: '12px 16px' }}>平仓时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reviewData.closed_positions.length === 0 ? (
                      <tr>
                        <td colSpan="6" style={{ padding: '30px', textAlign: 'center', color: 'var(--text-dark)' }}>
                          暂无已平仓记录。
                        </td>
                      </tr>
                    ) : (
                      reviewData.closed_positions.map((pos, idx) => (
                        <tr key={pos.position_id || idx} style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', color: '#fff' }}>
                          <td style={{ padding: '12px 16px' }}>
                            <strong>{pos.name}</strong>
                            <span style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-dark)', marginLeft: '6px' }}>{pos.code}</span>
                          </td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', fontWeight: 'bold', color: (pos.realized_pnl || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                            {(pos.realized_pnl || 0) >= 0 ? '+' : ''}{pos.realized_pnl?.toFixed(2)}
                          </td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', color: (pos.realized_return_pct || 0) >= 0 ? 'var(--green-primary)' : '#f87171' }}>
                            {(pos.realized_return_pct || 0) >= 0 ? '+' : ''}{(pos.realized_return_pct || 0).toFixed(2)}%
                          </td>
                          <td style={{ padding: '12px 16px', textAlign: 'right', color: 'var(--text-secondary)' }}>{pos.holding_days ?? '--'}</td>
                          <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{pos.closed_reason || '--'}</td>
                          <td style={{ padding: '12px 16px', color: 'var(--text-secondary)' }}>{pos.closed_at || '--'}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </>
          )}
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

              <div className="input-group">
                <span className="input-label">卖出原因</span>
                <input
                  type="text"
                  className="glow-input"
                  value={sellReason}
                  onChange={(e) => setSellReason(e.target.value)}
                  placeholder="例如：达到止盈目标、触发止损、手动换股等"
                />
              </div>

              <div className="input-group">
                <span className="input-label">纪律标签</span>
                <select
                  className="glow-input"
                  value={sellDisciplineTag}
                  onChange={(e) => setSellDisciplineTag(e.target.value)}
                >
                  <option value="take_profit">止盈离场</option>
                  <option value="stop_loss">止损离场</option>
                  <option value="trailing_exit">移动止盈触发</option>
                  <option value="manual_switch">手动换股</option>
                  <option value="manual_reduce">手动减仓</option>
                  <option value="manual_other">其他手动操作</option>
                </select>
              </div>

              <div className="input-group">
                <span className="input-label">交易备注</span>
                <textarea
                  className="glow-input"
                  rows="2"
                  value={sellNotes}
                  onChange={(e) => setSellNotes(e.target.value)}
                  placeholder="记录本次平仓的思考、市场背景等..."
                />
              </div>

              <div style={{ display: 'flex', gap: '12px' }}>
                <div className="input-group" style={{ flex: 1 }}>
                  <span className="input-label">手续费</span>
                  <input
                    type="number" step="0.1"
                    className="glow-input"
                    value={sellFee}
                    onChange={(e) => setSellFee(e.target.value)}
                    placeholder="0.0"
                  />
                </div>
                <div className="input-group" style={{ flex: 1 }}>
                  <span className="input-label">印花税</span>
                  <input
                    type="number" step="0.1"
                    className="glow-input"
                    value={sellTax}
                    onChange={(e) => setSellTax(e.target.value)}
                    placeholder="0.0"
                  />
                </div>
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

      {/* 弹窗：离场策略编辑 */}
      {showExitStrategyDialog && selectedPosForStrategy && (
        <div className="glass-modal-overlay">
          <div className="glass-modal">
            <div className="modal-header">
              <span className="modal-title">⚙️ 编辑离场策略</span>
            </div>

            <div className="modal-body">
              <div style={{ background: 'rgba(0,0,0,0.2)', padding: '12px', borderRadius: '8px', fontSize: '14px', borderLeft: '3px solid var(--gold-primary)' }}>
                <strong>{selectedPosForStrategy.name}</strong>
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: '12px', color: 'var(--text-dark)', marginLeft: '8px' }}>
                  {selectedPosForStrategy.code}
                </span>
                <div style={{ marginTop: '4px', fontSize: '12px', color: 'var(--text-secondary)' }}>
                  成本 {selectedPosForStrategy.cost_price?.toFixed(2)} × {selectedPosForStrategy.quantity} 股
                  · 当前 {selectedPosForStrategy.current_price?.toFixed(2)}
                </div>
              </div>

              <div className="input-group">
                <span className="input-label">止损百分比 (负数, 如 -5.0)</span>
                <input
                  type="number" step="0.1"
                  className="glow-input"
                  value={strategyForm.stop_loss_pct}
                  onChange={(e) => setStrategyForm({ ...strategyForm, stop_loss_pct: e.target.value })}
                  placeholder="-5.0"
                />
              </div>

              <div className="input-group">
                <span className="input-label">目标止盈百分比 (正数, 如 10.0)</span>
                <input
                  type="number" step="0.1"
                  className="glow-input"
                  value={strategyForm.target_profit_pct}
                  onChange={(e) => setStrategyForm({ ...strategyForm, target_profit_pct: e.target.value })}
                  placeholder="10.0"
                />
              </div>

              <div className="input-group">
                <span className="input-label">移动止盈触发百分比 (正数, 如 5.0)</span>
                <input
                  type="number" step="0.1"
                  className="glow-input"
                  value={strategyForm.trailing_trigger_pct}
                  onChange={(e) => setStrategyForm({ ...strategyForm, trailing_trigger_pct: e.target.value })}
                  placeholder="5.0"
                />
              </div>

              <div className="input-group">
                <span className="input-label">移动止盈回撤百分比 (正数, 如 1.5)</span>
                <input
                  type="number" step="0.1"
                  className="glow-input"
                  value={strategyForm.trailing_drawdown_pct}
                  onChange={(e) => setStrategyForm({ ...strategyForm, trailing_drawdown_pct: e.target.value })}
                  placeholder="1.5"
                />
              </div>
            </div>

            <div className="modal-footer">
              <button className="sec-btn" onClick={() => setShowExitStrategyDialog(false)}>
                取消
              </button>
              <button className="gold-btn" onClick={handleSaveExitStrategy} disabled={isSavingStrategy}>
                {isSavingStrategy ? '保存中...' : '保存策略'}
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

function SectionCandidates({ title, color, candidates, onCloneToPlan, onUpgrade }) {
  if (!candidates || candidates.length === 0) return null;
  const isWatch = title.includes('11-20');
  const isBackup = title.includes('4-10');

  return (
    <div style={{ marginBottom: '24px' }}>
      <h3 style={{ color, borderBottom: `2px solid ${color}`, paddingBottom: '8px', marginBottom: '14px' }}>
        {title} ({candidates.length}只)
      </h3>
      <div className="cards-grid">
        {candidates.map((stock) => (
          <div key={stock.snapshot_id} className="stock-card">
            <div className="card-header">
              <div className="stock-identity">
                <span className="stock-name">
                  <span style={{ color, marginRight: '6px' }}>#{stock.rank}</span>
                  {stock.name}
                </span>
                <span className="stock-code">{stock.code}</span>
              </div>
              <div className="score-badge">
                <span className="score-val">{stock.total_score.toFixed(1)}</span>
                <div className="score-lbl">综合评分</div>
              </div>
            </div>

            <div className="stock-badges">
              <span className={`level-badge ${stock.layer}`}>候选层 {stock.layer}</span>
              <span className="concept-badge">题材: {stock.theme || '未知'}</span>
            </div>

            {stock.trading_strategy && Object.keys(stock.trading_strategy).length > 0 && (
              <div style={{ background: 'rgba(0,0,0,0.15)', padding: '10px', borderRadius: '8px', marginTop: '10px', fontSize: '12px', color: 'var(--text-secondary)', textAlign: 'left', lineHeight: '1.6' }}>
                <div style={{ color: 'var(--gold-primary)', fontWeight: 'bold', marginBottom: '4px' }}>📋 交易策略</div>
                {stock.trading_strategy.buy_timing && <div>买入时机: {stock.trading_strategy.buy_timing}</div>}
                {stock.trading_strategy.position_suggestion && <div>仓位建议: {stock.trading_strategy.position_suggestion}</div>}
                {stock.trading_strategy.entry_conditions?.length > 0 && (
                  <div>入场条件: {stock.trading_strategy.entry_conditions.join('；')}</div>
                )}
                {stock.trading_strategy.take_profit_strategy?.length > 0 && (
                  <div>止盈: {stock.trading_strategy.take_profit_strategy.join('；')}</div>
                )}
                {stock.trading_strategy.stop_loss_strategy?.length > 0 && (
                  <div>止损: {stock.trading_strategy.stop_loss_strategy.join('；')}</div>
                )}
                {stock.trading_strategy.invalid_conditions?.length > 0 && (
                  <div>放弃条件: {stock.trading_strategy.invalid_conditions.join('、')}</div>
                )}
              </div>
            )}

            <div className="detail-row" style={{ marginTop: '10px' }}>
              <span className="detail-label">买入触发信号条件</span>
            </div>
            <div style={{ background: 'rgba(0,0,0,0.2)', padding: '8px', borderRadius: '6px', fontSize: '12px', color: '#fff', borderLeft: `3px solid ${color}`, minHeight: '32px', marginBottom: '10px', textAlign: 'left' }}>
              {stock.buy_trigger_condition || '满足主线高开、成交量健康。'}
            </div>

            <div className="detail-row">
              <span className="detail-label">初排粗排评分</span>
              <span className="detail-value" style={{ fontFamily: 'var(--font-mono)' }}>
                {stock.first_score?.toFixed(1) || '0.0'}
              </span>
            </div>

            {stock.reference_price > 0 && (
              <div className="detail-row">
                <span className="detail-label">参考价格</span>
                <span className="detail-value" style={{ fontFamily: 'var(--font-mono)', color: 'var(--gold-primary)' }}>
                  {stock.reference_price.toFixed(2)} 元
                </span>
              </div>
            )}

            <div className="card-footer">
              {isWatch ? (
                <button
                  className="sec-btn"
                  style={{ fontSize: '13px', padding: '6px 14px', cursor: 'not-allowed', color: '#9ca3af' }}
                  disabled
                >
                  👁️ 观察池不交易
                </button>
              ) : isBackup ? (
                <button
                  className="gold-btn"
                  style={{ fontSize: '13px', padding: '6px 14px', background: 'rgba(255,165,0,0.2)', color: 'var(--gold-primary)' }}
                  onClick={() => onUpgrade(stock)}
                >
                  ⚠️ 强制提升为计划
                </button>
              ) : (
                <button
                  className="gold-btn"
                  style={{ fontSize: '13px', padding: '6px 14px' }}
                  onClick={() => onCloneToPlan(stock)}
                >
                  🧬 克隆为买入计划
                </button>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default App;

