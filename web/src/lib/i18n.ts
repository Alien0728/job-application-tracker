// 界面文字：中文 / English。值可以是字符串（{name} 占位）或函数（英文要处理单复数时用）。缺的 key 退回中文。
// 存进数据库的值不随语言变（换语言不改数据），这里只管显示出来的文字。
export type Lang = 'zh' | 'en';
export const LANGS: readonly Lang[] = ['zh', 'en'];
export type Vars = Record<string, string | number>;
type Entry = string | ((v: Vars) => string);

const plural = (n: string | number, one: string, many: string) => `${n} ${Number(n) === 1 ? one : many}`;

const I18N: Record<Lang, Record<string, Entry>> = {
  zh: {
    'app.title': '求职投递看板', 'app.sub': '记下每一份投递，跟进每一个阶段。拖动卡片即可改状态。',
    'lang.btn': 'EN', 'lang.aria': 'Switch to English（切换到英文）',
    'up.btn': '接下来', 'info.btn': '数据与备份', 'add.btn': '＋ 新增投递',
    'aria.summary': '投递概况', 'aria.funnel': '按阶段筛选', 'aria.view': '视图', 'close': '关闭',
    'search.ph': '搜索公司、职位、备注…', 'search.aria': '搜索',
    'filter.locAria': '按地点筛选', 'filter.modeAria': '按工作方式筛选', 'filter.typeAria': '按工作类型筛选',
    'filter.allLoc': '全部地点', 'filter.allMode': '全部方式', 'filter.allType': '全部类型', 'filter.clear': '清除筛选',
    'filter.option': '{name}（{n}）',
    'view.board': '看板', 'view.list': '列表',
    'loading.title': '正在读取投递记录…', 'loading.text': '正在连接本地 SQLite 数据库。',
    'up.empty': '给投递填上「下一步」和日期，面试、笔试、跟进提醒都会排在这里。',
    'info.backupTitle': '备份与导出', 'info.backup': '导出备份', 'info.import': '导入备份', 'info.csv': '导出 CSV',
    'info.backupNote': '「导出备份」得到一个 .json 文件，换电脑或误删时用「导入备份」恢复；CSV 可以用 Excel 打开。',
    'info.whereTitle': '数据保存在哪',
    'info.whereText': '记录存在本机的 SQLite 数据库文件里，不联网、不上传。换浏览器也能看到同样的记录。启动窗口关掉后就无法保存，重新双击「启动求职看板.command」即可。',
    'info.stagesTitle': '阶段说明',
    'info.stagesText': 'Review = 对方已经看过你的简历，卡片上可以直接点「+1 查看」记录被看了几次。有回音 = 进入测评、面试、Offer，或收到拒信。已投递 / Review 超过 14 天没有变化的卡片会标上「久无回音」，可以考虑跟进或归档。招聘已关闭 = 公司下架了这个职位、不再招人（投过的投递日期会保留）。',
    'db.path': '数据库：{p}',
    'dlg.add': '新增投递', 'dlg.edit': '编辑投递',
    'fs.status': '状态', 'fs.views': '简历被查看', 'fs.job': '职位', 'fs.material': '材料与联系人', 'fs.next': '下一步', 'fs.history': '状态记录',
    'views.dateAria': '查看日期', 'views.add': '＋ 记一次查看',
    'views.hint': 'JobStreet / LinkedIn 提示「雇主查看了你的简历」时记一次。「已投递」的投递记第一次查看会自动转到 Review。',
    'views.note': '次 · 最近 {d}', 'views.noneNote': '次 · 还没有记录', 'views.delAria': '删除 {d} 这次查看', 'views.delTitle': '删除这一次',
    'f.company': '公司', 'f.role': '职位', 'f.location': '地点', 'f.workMode': '工作方式', 'f.jobType': '工作类型',
    'f.channel': '渠道', 'f.salary': '薪资范围', 'f.appliedAt': '投递日期', 'f.url': '职位链接', 'f.resume': '用的简历',
    'f.contact': '联系人', 'f.nextStep': '要做什么', 'f.nextDate': '日期', 'f.notes': '备注', 'f.contractMonths': '合同月数',
    'ph.location': '新加坡 / 新山 / 吉隆坡', 'ph.channel': 'JobStreet / LinkedIn / 猎头', 'ph.salary': '例：SGD 5,000–6,500 / 月',
    'ph.contact': 'HR / 猎头名字、Email', 'ph.nextStep': '例：二面（技术）、跟进 HR', 'ph.notes': 'JD 重点、面试问到的题、对方的反馈…',
    'hint.appliedAt': '选「已投递 / Review」时自动填今天，选其他状态会清空',
    'months.ph': '几', 'months.aria': '合同期（月）', 'months.unit': '个月', 'months.text': '{n} 个月',
    'url.open': '打开 ↗', 'url.fill': '自动填写', 'url.filling': '读取中…',
    'url.hint': '粘贴 LinkedIn、公司招聘官网等的职位链接，自动读出公司、职位、地点等，只填空着的格子。',
    'url.filled': '已从链接填入：{list}', 'url.nothingNew': '读到了职位信息，但这些格子都已经填好了，没有改动。',
    'url.nothing': '这个页面里没认出职位信息，请手动填写。', 'url.channelOnly': '{e}已填入渠道 {c}。',
    'resume.none': '未选', 'resume.en': '英文简历', 'resume.ats': 'ATS 版简历', 'resume.zh': '中文简历', 'resume.other': '其他',
    'btn.delete': '删除', 'btn.confirmDelete': '再点一次确认删除', 'btn.cancel': '取消', 'btn.discard': '放弃修改', 'btn.save': '保存',
    'st.wish': '想投', 'st.applied': '已投递', 'st.review': 'Review', 'st.assess': '测评/笔试', 'st.interview': '面试中',
    'st.offer': 'Offer', 'st.rejected': '未通过', 'st.filled': '招聘已关闭', 'st.closed': '已放弃', 'col.ended': '已结束',
    'backup.last': '上次导出备份：{d}', 'backup.never': '还没有导出过备份', 'backup.noRecords': '还没有记录', 'backup.stale': '已经 {n} 天没导出备份了',
    'm.sent': '已投递', 'm.sentNote': '近 7 天 {n} 份', 'm.active': '进行中', 'm.activeNote': '已投递 · Review · 测评 · 面试',
    'm.viewed': '简历被查看', 'm.viewedNote': '共被看 {n} 次', 'm.none': '还没有记录', 'm.replied': '有回音', 'm.notSent': '还没有投递',
    'm.interviews': '拿到面试', 'm.interviewsNote': '含已到 Offer 的', 'm.offer': 'Offer', 'm.offerNone': '加油', 'sep': '、',
    'funnel.all': '全部',
    'up.urgent': '{n} 项今天到期或已过期', 'up.count': '{n} 项待办', 'up.none': '没有待办',
    'up.overdue': '已过 {n} 天 · {c}', 'up.today': '今天 · {c}', 'up.follow': '跟进',
    'card.aria': '{c} {r}，{s}', 'card.noCompany': '未填公司', 'card.appliedToday': '今天投递', 'card.appliedDays': '投递 {n} 天',
    'card.views': '被查看 {n} 次', 'card.lastView': '最近一次：{d}', 'card.plusOneTitle': '对方又看了一次简历（记今天）',
    'card.plusOneAria': '{c} 简历被查看 +1', 'card.plusOne': '+1 查看', 'card.stale': '久无回音 · {n} 天没变化', 'card.next': '下一步',
    'empty.title': '还没有投递记录', 'empty.text': '点右上角「新增投递」记下第一份申请。填好状态和下一步，之后在这里拖动卡片推进阶段。',
    'empty.readonly': '投递记录添加后会显示在这里。',
    'nomatch.title': '没有符合条件的投递', 'nomatch.text': '换个关键词、地点或工作方式，或者清除筛选看全部。',
    'col.drop': '拖到这里', 'col.none': '暂无',
    'th.company': '公司 / 职位', 'th.status': '状态', 'th.mode': '方式', 'th.type': '类型', 'th.location': '地点', 'th.channel': '渠道',
    'th.applied': '投递日期', 'th.created': '创建时间', 'th.views': '被查看', 'th.lastChange': '状态更新',
    'td.views': '{n} 次', 'td.daysAgo': '{n} 天前',
    'sort.click': '点击排序', 'sort.desc': '再点一次降序', 'sort.reset': '再点一次恢复默认排序（最新创建在前）',
    'err.http': '服务返回 {s}', 'err.offline': '连不上本地服务。请双击文件夹里的「启动求职看板.command」，然后在它打开的网址里使用看板。',
    'err.goneHint': '提示：这条记录已经在别的标签页删除了。', 'err.changedHint': '提示：这条记录刚在别的标签页改过，保存时会自动合并两边的修改。',
    'err.goneElsewhere': '这条记录已经在别处删除了。', 'err.busy': '别的标签页一直在改这条记录，请稍后再试。',
    'err.goneNotSaved': '这条记录已经在别的标签页删除了，你的修改没有保存。',
    'err.clash': '别的标签页也改了：{list}。现在显示的是你填的，确认后再点一次保存。', 'err.clashItem': '{l}（那边是「{v}」）', 'err.emptyValue': '（空）',
    'err.required': '公司和职位必须填写。', 'err.months': '合同月数要填 1–{max} 的整数，不确定可以留空。',
    'err.unsaved': '有修改还没保存：点「保存」，或再点一次「放弃修改」关闭。',
    'toast.moveFail': '没改成：{e}', 'toast.viewFail': '没记上：{e}', 'toast.viewed': '{c}：简历被查看第 {n} 次', 'toast.toReview': ' · 已转到 Review',
    'toast.saved': '已保存', 'toast.savedMerged': '已保存（同时保留了别的标签页的修改）', 'toast.added': '已添加：{c}',
    'toast.saveFail': '没保存成功：{e}', 'toast.deleted': '已删除：{c}', 'toast.deleteFail': '没删除成功：{e}', 'toast.backup': '备份已导出',
    'import.done': '导入完成：新增 {a} 条，更新 {u} 条', 'import.unchanged': '，{n} 条已是最新', 'import.skipped': '，跳过 {n} 条（看板里的更新或格式不对）',
    'import.fail': '导入失败：{e}', 'import.badFile': '请选择本看板导出的 .json 备份文件。',
    'csv.salary': '薪资', 'csv.views': '被查看次数', 'csv.resume': '简历', 'csv.nextStep': '下一步', 'csv.nextDate': '下一步日期', 'csv.url': '链接',
    'file.csv': '求职投递-{d}.csv', 'file.backup': '求职投递备份-{d}.json',
  },
  en: {
    'app.title': 'Job Application Tracker', 'app.sub': 'Log every application and follow up on every stage. Drag a card to change its status.',
    'lang.btn': '中文', 'lang.aria': '切换到中文 (Switch to Chinese)',
    'up.btn': 'Up next', 'info.btn': 'Data & backup', 'add.btn': '+ Add application',
    'aria.summary': 'Overview', 'aria.funnel': 'Filter by stage', 'aria.view': 'View', 'close': 'Close',
    'search.ph': 'Search company, role, notes…', 'search.aria': 'Search',
    'filter.locAria': 'Filter by location', 'filter.modeAria': 'Filter by work mode', 'filter.typeAria': 'Filter by job type',
    'filter.allLoc': 'All locations', 'filter.allMode': 'All work modes', 'filter.allType': 'All job types', 'filter.clear': 'Clear filters',
    'filter.option': '{name} ({n})',
    'view.board': 'Board', 'view.list': 'List',
    'loading.title': 'Loading applications…', 'loading.text': 'Connecting to the local SQLite database.',
    'up.empty': 'Give an application a next step and a date, and interviews, tests and follow-ups line up here.',
    'info.backupTitle': 'Backup & export', 'info.backup': 'Export backup', 'info.import': 'Import backup', 'info.csv': 'Export CSV',
    'info.backupNote': 'Export backup saves a .json file; use Import backup to restore it on a new computer or after deleting something. The CSV opens in Excel.',
    'info.whereTitle': 'Where your data lives',
    'info.whereText': 'Applications are stored in a SQLite file on this computer. Nothing goes online, and every browser sees the same data. Once the launcher window is closed nothing can be saved; double-click 启动求职看板.command (or .bat) to start it again.',
    'info.stagesTitle': 'About the stages',
    'info.stagesText': 'Review = the employer has seen your profile; click "+1 view" on the card to count how often. Reply rate counts applications that reached an assessment, interview or offer, or got a rejection. Applied / Review cards with no change for 14 days are flagged "No reply", so you can follow up or close them. Job closed = the employer took the job down and stopped hiring (the applied date is kept if you had applied).',
    'db.path': 'Database: {p}',
    'dlg.add': 'Add application', 'dlg.edit': 'Edit application',
    'fs.status': 'Status', 'fs.views': 'Profile views', 'fs.job': 'Job', 'fs.material': 'Resume & contact', 'fs.next': 'Next step', 'fs.history': 'Status history',
    'views.dateAria': 'View date', 'views.add': '+ Log a view',
    'views.hint': 'Log one when JobStreet / LinkedIn says an employer viewed your profile. The first view moves an Applied application to Review.',
    'views.note': ({ n, d }) => `${n === 1 ? 'view' : 'views'} · last ${d}`, 'views.noneNote': 'views · none yet',
    'views.delAria': 'Remove the view on {d}', 'views.delTitle': 'Remove this view',
    'f.company': 'Company', 'f.role': 'Role', 'f.location': 'Location', 'f.workMode': 'Work mode', 'f.jobType': 'Job type',
    'f.channel': 'Channel', 'f.salary': 'Salary range', 'f.appliedAt': 'Applied on', 'f.url': 'Job link', 'f.resume': 'Resume used',
    'f.contact': 'Contact', 'f.nextStep': 'What to do', 'f.nextDate': 'Date', 'f.notes': 'Notes', 'f.contractMonths': 'Contract months',
    'ph.location': 'Singapore / Johor Bahru / Kuala Lumpur', 'ph.channel': 'JobStreet / LinkedIn / recruiter', 'ph.salary': 'e.g. SGD 5,000–6,500 / month',
    'ph.contact': 'HR or recruiter name, email', 'ph.nextStep': 'e.g. 2nd interview (technical), follow up with HR', 'ph.notes': 'Key points of the JD, interview questions, feedback…',
    'hint.appliedAt': 'Filled with today when you pick Applied / Review',
    'months.ph': '?', 'months.aria': 'Contract length (months)', 'months.unit': 'months', 'months.text': ({ n }) => plural(n, 'month', 'months'),
    'url.open': 'Open ↗', 'url.fill': 'Auto-fill', 'url.filling': 'Reading…',
    'url.hint': 'Paste a job link from LinkedIn, a company careers page and so on to fill in the company, role, location and more. Only empty fields are filled.',
    'url.filled': 'Filled in from the link: {list}', 'url.nothingNew': 'Found the job details, but those fields were already filled in, so nothing changed.',
    'url.nothing': "Couldn't find job details on this page. Fill them in by hand.", 'url.channelOnly': '{e} Set the channel to {c}.',
    'resume.none': 'Not set', 'resume.en': 'English resume', 'resume.ats': 'ATS resume', 'resume.zh': 'Chinese resume', 'resume.other': 'Other',
    'btn.delete': 'Delete', 'btn.confirmDelete': 'Click again to delete', 'btn.cancel': 'Cancel', 'btn.discard': 'Discard changes', 'btn.save': 'Save',
    'st.wish': 'Wishlist', 'st.applied': 'Applied', 'st.review': 'Review', 'st.assess': 'Assessment', 'st.interview': 'Interviewing',
    'st.offer': 'Offer', 'st.rejected': 'Rejected', 'st.filled': 'Job closed', 'st.closed': 'Withdrawn', 'col.ended': 'Ended',
    'backup.last': 'Last backup: {d}', 'backup.never': 'Never backed up', 'backup.noRecords': 'No applications yet',
    'backup.stale': ({ n }) => `No backup for ${plural(n, 'day', 'days')}`,
    'm.sent': 'Applied', 'm.sentNote': '{n} in the last 7 days', 'm.active': 'In progress', 'm.activeNote': 'Applied · Review · Assessment · Interview',
    'm.viewed': 'Profiles viewed', 'm.viewedNote': ({ n }) => `${plural(n, 'view', 'views')} in total`, 'm.none': 'None yet',
    'm.replied': 'Reply rate', 'm.notSent': 'Nothing sent yet',
    'm.interviews': 'Interviews', 'm.interviewsNote': 'Including offers', 'm.offer': 'Offers', 'm.offerNone': 'Keep going', 'sep': ', ',
    'funnel.all': 'All',
    'up.urgent': '{n} due today or overdue', 'up.count': '{n} to do', 'up.none': 'Nothing to do',
    'up.overdue': ({ n, c }) => `${plural(n, 'day', 'days')} overdue · ${c}`, 'up.today': 'Today · {c}', 'up.follow': 'Follow up',
    'card.aria': '{c} {r}, {s}', 'card.noCompany': 'No company', 'card.appliedToday': 'Applied today', 'card.appliedDays': 'Applied {n}d ago',
    'card.views': ({ n }) => `Viewed ${n}×`, 'card.lastView': 'Last: {d}', 'card.plusOneTitle': 'They viewed your profile again (logs today)',
    'card.plusOneAria': '{c}: profile viewed +1', 'card.plusOne': '+1 view', 'card.stale': ({ n }) => `No reply · no change for ${plural(n, 'day', 'days')}`, 'card.next': 'Next step',
    'empty.title': 'No applications yet', 'empty.text': 'Click "Add application" at the top right to log your first one. Set its status and next step, then drag the card along as it moves forward.',
    'empty.readonly': 'Applications show up here once they are added.',
    'nomatch.title': 'No matching applications', 'nomatch.text': 'Try another keyword, location or work mode, or clear the filters to see everything.',
    'col.drop': 'Drop here', 'col.none': 'None',
    'th.company': 'Company / Role', 'th.status': 'Status', 'th.mode': 'Mode', 'th.type': 'Type', 'th.location': 'Location', 'th.channel': 'Channel',
    'th.applied': 'Applied', 'th.created': 'Created', 'th.views': 'Views', 'th.lastChange': 'Last update',
    'td.views': '{n}', 'td.daysAgo': '{n}d ago',
    'sort.click': 'Click to sort', 'sort.desc': 'Click again to sort descending', 'sort.reset': 'Click again for the default order (newest first)',
    'err.http': 'The server returned {s}', 'err.offline': "Can't reach the local server. Double-click 启动求职看板.command (or .bat) in the folder, then use the board at the address it opens.",
    'err.goneHint': 'Note: this application was deleted in another tab.', 'err.changedHint': 'Note: this application was just changed in another tab; saving merges both sets of changes.',
    'err.goneElsewhere': 'This application was deleted somewhere else.', 'err.busy': 'Another tab keeps changing this application. Try again in a moment.',
    'err.goneNotSaved': 'This application was deleted in another tab, so your changes were not saved.',
    'err.clash': 'Another tab changed this too: {list}. The form shows your values; click Save again to keep them.', 'err.clashItem': '{l} (there: "{v}")', 'err.emptyValue': '(empty)',
    'err.required': 'Company and role are required.', 'err.months': 'Contract length must be a whole number of months from 1 to {max}, or left empty.',
    'err.unsaved': 'You have unsaved changes: click Save, or click Discard changes again to close.',
    'toast.moveFail': 'Not moved: {e}', 'toast.viewFail': 'Not logged: {e}', 'toast.viewed': '{c}: profile view #{n}', 'toast.toReview': ' · moved to Review',
    'toast.saved': 'Saved', 'toast.savedMerged': 'Saved (kept the changes from another tab too)', 'toast.added': 'Added: {c}',
    'toast.saveFail': 'Not saved: {e}', 'toast.deleted': 'Deleted: {c}', 'toast.deleteFail': 'Not deleted: {e}', 'toast.backup': 'Backup exported',
    'import.done': 'Imported: {a} added, {u} updated', 'import.unchanged': ', {n} already up to date', 'import.skipped': ', {n} skipped (newer on the board, or malformed)',
    'import.fail': 'Import failed: {e}', 'import.badFile': 'Choose a .json backup exported from this board.',
    'csv.salary': 'Salary', 'csv.views': 'Profile views', 'csv.resume': 'Resume', 'csv.nextStep': 'Next step', 'csv.nextDate': 'Next step date', 'csv.url': 'Link',
    'file.csv': 'job-applications-{d}.csv', 'file.backup': 'job-applications-backup-{d}.json',
  },
};

export function translate(lang: Lang, key: string, vars: Vars = {}): string {
  const v = I18N[lang][key] ?? I18N.zh[key] ?? key;
  return typeof v === 'function' ? v(vars) : v.replace(/\{(\w+)\}/g, (m, k: string) => String(vars[k] ?? m));
}
export type T = (key: string, vars?: Vars) => string;

export const localeOf = (lang: Lang): string => (lang === 'en' ? 'en-GB' : 'zh-CN');

// 第一次打开跟浏览器语言走：zh* 用中文，其他用英文
export function initialLang(): Lang {
  let saved: string | null = null;
  try { saved = localStorage.getItem('jt-lang'); } catch { /* 隐私模式等 */ }
  if (saved === 'zh' || saved === 'en') return saved;
  return /^zh\b/i.test(navigator.language || '') ? 'zh' : 'en';
}

const REGION_EN: Record<string, string> = { 新加坡: 'Singapore', 新山: 'Johor Bahru', 吉隆坡: 'Kuala Lumpur', 槟城: 'Penang', 远程: 'Remote' };
export const regionLabel = (lang: Lang, r: string): string => (lang === 'en' ? REGION_EN[r] || r : r);

// 「用的简历」存的是中文值，显示时翻译
export const RESUME_OPTIONS = [
  { value: '', key: 'resume.none' },
  { value: '英文简历', key: 'resume.en' },
  { value: 'ATS 版简历', key: 'resume.ats' },
  { value: '中文简历', key: 'resume.zh' },
  { value: '其他', key: 'resume.other' },
] as const;
export function resumeLabel(t: T, v: string): string {
  const o = RESUME_OPTIONS.find(x => x.value && x.value === v);
  return o ? t(o.key) : v;
}

export const SUGGEST: Record<Lang, { location: readonly string[]; channel: readonly string[] }> = {
  zh: { location: ['新加坡', '新山', '吉隆坡', '槟城', '远程'], channel: ['JobStreet', 'LinkedIn', '公司官网', '猎头', '内推', 'Email', 'MyCareersFuture'] },
  en: { location: ['Singapore', 'Johor Bahru', 'Kuala Lumpur', 'Penang', 'Remote'], channel: ['JobStreet', 'LinkedIn', 'Company website', 'Recruiter', 'Referral', 'Email', 'MyCareersFuture'] },
};
