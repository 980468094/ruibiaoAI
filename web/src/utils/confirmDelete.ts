import { ElMessage, ElMessageBox } from 'element-plus';

/**
 * 通用「确认删除」流程：确认框 → 调用删除 API → 按返回码提示并刷新列表。
 * 系统管理各页面的 del() 此前是逐份复制的同一段逻辑，统一收口到此处。
 *
 * @param delRequest 返回 { code } 的删除请求（如 DelObj(row.id)）
 * @param row        当前行数据（取 row.id 作为提示定位，删除请求由 delRequest 决定）
 * @param entityName 实体名，用于确认框文案（如 '用户'、'角色'）
 * @param onDeleted  删除成功后的回调（通常是 crudExpose.doRefresh()）
 */
export function confirmDelete(
	delRequest: Promise<{ code: number; msg?: string }>,
	entityName: string,
	onDeleted: () => void
) {
	ElMessageBox.confirm(`确定删除该${entityName}吗？`, '提示', {
		confirmButtonText: '确定',
		cancelButtonText: '取消',
		type: 'warning',
	}).then(() => {
		delRequest.then((res: any) => {
			if (res.code === 2000) {
				onDeleted();
				ElMessage.success('删除成功');
			} else {
				ElMessage.error(res.msg || '删除失败');
			}
		});
	});
}
