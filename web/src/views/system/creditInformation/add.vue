<template>

<el-card class="box-card credit-library-card">
    <div class="credit-page-header">
      <div @click="handleBack" class="flex title">
        <el-icon><Back /></el-icon>
        <div>返回资信库 &nbsp;|</div>
      </div>
      <div class="mune"> {{ router.currentRoute.value.query.name }}</div>
    </div>
    <el-tabs type="border-card" class="credit-tabs">
      <el-tab-pane label="企业信息" lazy>
		<baseInfo></baseInfo>
	  </el-tab-pane>
      <el-tab-pane lazy label="企业资质" class="credit-tab-pane"><businessLicense></businessLicense></el-tab-pane>
      <el-tab-pane lazy label="企业业绩" class="credit-tab-pane"><projectPerformance></projectPerformance></el-tab-pane>
      <el-tab-pane lazy label="财务信息" class="credit-tab-pane"><financialInfor></financialInfor></el-tab-pane>
	    <el-tab-pane lazy label="人员管理" class="credit-tab-pane"><projectPer></projectPer></el-tab-pane>
      <el-tab-pane lazy label="企业荣誉证书" class="credit-tab-pane"><industryStandard></industryStandard></el-tab-pane>
      <el-tab-pane lazy label="企业专利" class="credit-tab-pane"><enterprisePatent></enterprisePatent></el-tab-pane>
      <el-tab-pane lazy label="商务模板管理" class="credit-tab-pane"><businessTemplate></businessTemplate></el-tab-pane>
      <el-tab-pane lazy label="其他" class="credit-tab-pane"><otherDocuments></otherDocuments></el-tab-pane>
    </el-tabs>
  </el-card>

  

  
</template>

<script setup lang="ts">
import { UploadFilled,Calendar, Back  } from '@element-plus/icons-vue'
import { useRouter } from 'vue-router'
import baseInfo from './baseInfo/index.vue'
import projectPer from './projectPer/index.vue'
import businessLicense from './businessLicense/index.vue'
import projectPerformance from './projectPerformance/index.vue'
import financialInfor from './financialInfor/index.vue'
import industryStandard from './industryStandard/index.vue'
import enterprisePatent from './enterprisePatent/index.vue'
import otherDocuments from './otherDocuments/index.vue'
import businessTemplate from './businessTemplate/index.vue'

// 初始化路由
const router = useRouter()

// 返回按钮点击事件
const handleBack = () => {
  router.push('/api/credit/libraries/')
}
</script>

<style scoped lang="scss">

.flex{
  display: flex;
  align-items: center;
}
.credit-library-card {
  border-radius: 8px;
}

.credit-page-header {
  display: flex;
  align-items: center;
  margin-bottom: 14px;
}

.title{
  cursor: pointer;
  color: #858c99;
  font-family: PingFangSC, PingFang SC;
  font-size: 18px;
  font-weight: 400;
  height: 24px;
  line-height: 24px;
  margin-left: 4px;
}
.mune{
  margin-left: 5px;
  color: #333;
  font-family: PingFangSC, PingFang SC;
  font-size: 18px;
  font-weight: 500;
  height: 32px;
  line-height: 32px;
}

.credit-tabs > :deep(.el-tabs__content) {
  min-height: 560px;
  padding: 18px;
  background: #f6f8fb;
}

.credit-tab-pane {
  min-height: 520px;
}
</style>

<style>
.demo-tabs > .el-tabs__content {
  padding: 32px;
  color: #6b778c;
  font-size: 32px;
  font-weight: 600;
}
.demo-tabs .custom-tabs-label .el-icon {
  vertical-align: middle;
}
.demo-tabs .custom-tabs-label span {
  vertical-align: middle;
  margin-left: 4px;
}

/* 全局搜索栏关键字按钮不换行样式 - 统一所有子页面 */
.fc-search-bar {
  display: flex;
  flex-wrap: nowrap;
  min-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  white-space: nowrap;
}

.fc-search-bar .el-form--inline {
  display: flex;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.fc-search-bar .el-form-item {
  display: inline-block;
  margin-right: 15px;
  vertical-align: top;
  margin-bottom: 0;
  white-space: nowrap;
}

.fc-search-bar .el-form-item__content {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
}

.fc-search-bar .el-button {
  margin-right: 5px;
  white-space: nowrap;
}
</style>
