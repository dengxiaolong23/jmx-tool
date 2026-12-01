# -*- coding: utf-8 -*-
"""
JMeter 可视化脚本生成工具 - Web 版
基于 Flask 实现，支持 JMX 脚本生成 + 接口调试
"""

import os
import json
import threading
import traceback
import requests as http_requests
from flask import Flask, render_template, request, jsonify, send_from_directory, send_file
from datetime import datetime

app = Flask(__name__, template_folder='templates', static_folder='static')
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024  # 10MB 上限


@app.after_request
def add_no_cache_headers(resp):
    """禁止浏览器缓存页面，确保代码更新后刷新即生效"""
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp


# 项目根目录
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads", "csv")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)

# ============ 察看结果树 - 内存日志存储 ============
_result_logs = []          # 每次请求一条
_result_logs_lock = threading.Lock()
MAX_RESULTS = 500          # 最多保留 500 条
_result_seq = 0            # 自增序号


# ==================== JMX 生成核心逻辑 ====================

def escape_xml(s):
    """转义 XML 特殊字符"""
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def generate_jmx_xml(scene_name, threads=50, loops=10, ramp_time=10,
                     domain='36.155.99.84', port='8443', protocol='https',
                     path='/rds/api/recommend/video/engine/strategy',
                     method='POST', json_body='', get_params=None, assertions=None,
                     csv_params=None, headers=None):
    """生成 JMX XML 内容"""

    # 生成HTTP信息头管理器XML
    header_list = [(str(n).strip(), str(v).strip()) for n, v in (headers or []) if str(n).strip()]
    if not header_list:
        header_list = [('content-type', 'application/json')]
    headers_xml = ''
    for h_name, h_value in header_list:
        headers_xml += f'''
            <elementProp name="" elementType="Header">
              <stringProp name="Header.name">{escape_xml(h_name)}</stringProp>
              <stringProp name="Header.value">{escape_xml(h_value)}</stringProp>
            </elementProp>'''

    # 生成CSVDataSet XML
    csv_xml = ''
    if csv_params:
        for var_name, file_path in csv_params:
            escaped_path = escape_xml(file_path.replace('\\', '/'))
            csv_xml += f'''
        <CSVDataSet guiclass="TestBeanGUI" testclass="CSVDataSet" testname="{var_name}" enabled="true">
          <stringProp name="delimiter">,</stringProp>
          <stringProp name="fileEncoding">utf-8</stringProp>
          <stringProp name="filename">{escaped_path}</stringProp>
          <boolProp name="ignoreFirstLine">false</boolProp>
          <boolProp name="quotedData">false</boolProp>
          <boolProp name="recycle">true</boolProp>
          <stringProp name="shareMode">shareMode.all</stringProp>
          <boolProp name="stopThread">false</boolProp>
          <stringProp name="variableNames">{var_name}</stringProp>
        </CSVDataSet>
        <hashTree/>'''

    # 生成HTTP参数XML
    if method.upper() == 'POST' and json_body:
        escaped_json = escape_xml(json_body)
        params_xml = f'''
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
            <collectionProp name="Arguments.arguments">
              <elementProp name="" elementType="HTTPArgument">
                <boolProp name="HTTPArgument.always_encode">false</boolProp>
                <stringProp name="Argument.value">{escaped_json}</stringProp>
                <stringProp name="Argument.metadata">=</stringProp>
              </elementProp>
            </collectionProp>
          </elementProp>'''
    else:
        params_xml = '''
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
            <collectionProp name="Arguments.arguments"/>
          </elementProp>'''
        if get_params:
            for key, value in get_params:
                escaped_value = escape_xml(value)
                params_xml += f'''
              <elementProp name="{key}" elementType="HTTPArgument">
                <boolProp name="HTTPArgument.always_encode">true</boolProp>
                <stringProp name="Argument.name">{key}</stringProp>
                <stringProp name="Argument.value">{escaped_value}</stringProp>
                <stringProp name="Argument.metadata">=</stringProp>
              </elementProp>'''

    # 生成断言XML
    assertions_xml = ''
    if assertions:
        for i, (field, pattern, value) in enumerate(assertions, 1):
            escaped_value = escape_xml(value)
            assertions_xml += f'''
          <ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="响应断言{i}" enabled="true">
            <collectionProp name="Asserion.test_strings">
              <stringProp name="49">{escaped_value}</stringProp>
            </collectionProp>
            <stringProp name="Assertion.test_field">{field}</stringProp>
            <boolProp name="Assertion.assume_success">false</boolProp>
            <intProp name="Assertion.test_type">{pattern}</intProp>
            <stringProp name="Assertion.custom_message"></stringProp>
          </ResponseAssertion>
          <hashTree/>'''

    jmx_template = f'''<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.4.1">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="视频API-{scene_name}性能测试" enabled="true">
      <stringProp name="TestPlan.comments"></stringProp>
      <boolProp name="TestPlan.functional_mode">false</boolProp>
      <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
      <elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments" testname="用户定义的变量" enabled="true">
        <collectionProp name="Arguments.arguments"/>
      </elementProp>
      <stringProp name="TestPlan.user_define_classpath"></stringProp>
    </TestPlan>
    <hashTree>
      <ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="{scene_name}线程组" enabled="true">
        <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
        <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="循环控制器" enabled="true">
          <boolProp name="LoopController.continue_forever">false</boolProp>
          <intProp name="LoopController.loops">{loops}</intProp>
        </elementProp>
        <stringProp name="ThreadGroup.num_threads">{threads}</stringProp>
        <stringProp name="ThreadGroup.ramp_time">{ramp_time}</stringProp>
        <boolProp name="ThreadGroup.scheduler">false</boolProp>
        <stringProp name="ThreadGroup.duration"></stringProp>
        <stringProp name="ThreadGroup.delay"></stringProp>
        <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
      </ThreadGroup>
      <hashTree>
        <ConfigTestElement guiclass="HttpDefaultsGui" testclass="ConfigTestElement" testname="HTTP请求默认值" enabled="true">
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments" guiclass="HTTPArgumentsPanel" testclass="Arguments" testname="用户定义的变量" enabled="true">
            <collectionProp name="Arguments.arguments"/>
          </elementProp>
          <stringProp name="HTTPSampler.domain">{domain}</stringProp>
          <stringProp name="HTTPSampler.port">{port}</stringProp>
          <stringProp name="HTTPSampler.protocol">{protocol}</stringProp>
          <stringProp name="HTTPSampler.contentEncoding"></stringProp>
          <stringProp name="HTTPSampler.path"></stringProp>
          <stringProp name="HTTPSampler.concurrentPool">6</stringProp>
          <stringProp name="HTTPSampler.connect_timeout"></stringProp>
          <stringProp name="HTTPSampler.response_timeout"></stringProp>
        </ConfigTestElement>
        <hashTree/>
        <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="HTTP信息头管理器" enabled="true">
          <collectionProp name="HeaderManager.headers">{headers_xml}
          </collectionProp>
        </HeaderManager>
        <hashTree/>{csv_xml}
        <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="{scene_name}API" enabled="true">
          <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>{params_xml}
          <stringProp name="HTTPSampler.domain"></stringProp>
          <stringProp name="HTTPSampler.port"></stringProp>
          <stringProp name="HTTPSampler.protocol"></stringProp>
          <stringProp name="HTTPSampler.contentEncoding"></stringProp>
          <stringProp name="HTTPSampler.path">{path}</stringProp>
          <stringProp name="HTTPSampler.method">{method}</stringProp>
          <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
          <boolProp name="HTTPSampler.auto_redirects">false</boolProp>
          <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
          <boolProp name="HTTPSampler.DO_MULTIPART_POST">false</boolProp>
          <stringProp name="HTTPSampler.embedded_url_re"></stringProp>
          <stringProp name="HTTPSampler.connect_timeout"></stringProp>
          <stringProp name="HTTPSampler.response_timeout"></stringProp>
        </HTTPSamplerProxy>
        <hashTree>{assertions_xml}
        </hashTree>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>'''

    return jmx_template


# ==================== Flask 路由 ====================

@app.route('/')
def index():
    """主页"""
    return render_template('index.html')


@app.route('/api/upload_csv', methods=['POST'])
def api_upload_csv():
    """上传 CSV 文件，保存到 uploads/csv/ 返回可写入 JMX 的路径"""
    try:
        if 'file' not in request.files:
            return jsonify({'ok': False, 'error': '没有文件'}), 400
        f = request.files['file']
        if not f.filename:
            return jsonify({'ok': False, 'error': '未选择文件'}), 400

        # 重名自动加后缀
        original = f.filename
        name, ext = os.path.splitext(original)
        filepath = os.path.join(UPLOAD_DIR, original)
        counter = 1
        while os.path.exists(filepath):
            filepath = os.path.join(UPLOAD_DIR, f'{name}_{counter}{ext}')
            counter += 1

        f.save(filepath)
        # 返回相对于 JMeter 执行环境的路径：直接用绝对路径，JMeter 运行时能找到
        # 但在 Windows 上 JMeter 用正斜杠更稳
        jmx_path = filepath.replace('\\', '/')
        return jsonify({
            'ok': True,
            'filename': os.path.basename(filepath),
            'path': jmx_path,
            'size': os.path.getsize(filepath),
        })
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/api/generate', methods=['POST'])
def api_generate():
    """生成 JMX 脚本"""
    try:
        data = request.get_json() or {}

        scene_name = (data.get('scene_name') or '性能测试').strip()
        domain = (data.get('domain') or '36.155.99.84').strip()
        port = (data.get('port') or '8443').strip()
        protocol = (data.get('protocol') or 'https').strip()
        path = (data.get('path') or '/rds/api/recommend/video/engine/strategy').strip()
        method = (data.get('method') or 'POST').strip().upper()

        threads = int(data.get('threads') or 50)
        loops = int(data.get('loops') or 10)
        ramp_time = int(data.get('ramp_time') or 10)

        json_body = data.get('json_body', '') or ''
        get_params = data.get('get_params') or []
        assertions = data.get('assertions') or []
        csv_params = data.get('csv_params') or []
        headers_raw = data.get('headers') or []

        # 验证 JSON
        if method == 'POST' and json_body:
            try:
                json.loads(json_body)
            except json.JSONDecodeError as e:
                return jsonify({'success': False, 'error': f'JSON 格式错误: {str(e)}'}), 400

        # 解析 get_params
        parsed_get_params = []
        if method != 'POST' and get_params:
            for p in get_params:
                if isinstance(p, dict):
                    key = (p.get('key') or '').strip()
                    value = (p.get('value') or '').strip()
                    if key:
                        parsed_get_params.append((key, value))

        # 解析断言
        parsed_assertions = []
        if assertions:
            for a in assertions:
                if isinstance(a, dict):
                    field = (a.get('field') or '').strip()
                    pattern = str(a.get('pattern') or '2').strip()
                    value = (a.get('value') or '').strip()
                    if value:
                        parsed_assertions.append((field, pattern, value))

        # 解析 CSV 参数
        parsed_csv = []
        if csv_params:
            for c in csv_params:
                if isinstance(c, dict):
                    var = (c.get('var') or '').strip()
                    fp = (c.get('path') or '').strip()
                    if var and fp:
                        parsed_csv.append((var, fp))

        # 解析 HTTP 信息头
        parsed_headers = []
        if headers_raw:
            for h in headers_raw:
                if isinstance(h, dict):
                    name = (h.get('name') or '').strip()
                    value = (h.get('value') or '').strip()
                    if name:
                        parsed_headers.append((name, value))

        # 生成 XML
        jmx_content = generate_jmx_xml(
            scene_name=scene_name,
            threads=threads,
            loops=loops,
            ramp_time=ramp_time,
            domain=domain,
            port=port,
            protocol=protocol,
            path=path,
            method=method,
            json_body=json_body,
            get_params=parsed_get_params,
            assertions=parsed_assertions,
            csv_params=parsed_csv,
            headers=parsed_headers,
        )

        # 保存文件
        safe_name = ''.join(c for c in scene_name if c not in r'\/:*?"<>|') or 'test'
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'videoapi_performance_{safe_name}_{timestamp}.jmx'
        filepath = os.path.join(OUTPUT_DIR, filename)

        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(jmx_content)

        return jsonify({
            'success': True,
            'filename': filename,
            'filepath': filepath,
            'message': f'JMX 脚本生成成功: {filename}'
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/debug', methods=['POST'])
def api_debug():
    """接口调试 - 发送请求并返回结果"""
    try:
        data = request.get_json() or {}

        url = (data.get('url') or '').strip()
        method = (data.get('method') or 'POST').strip().upper()
        headers = data.get('headers') or {}
        body = data.get('body') or ''
        timeout = int(data.get('timeout') or 30)

        # 构建完整 URL
        if not url.startswith('http'):
            domain = (data.get('domain') or '36.155.99.84').strip()
            port = (data.get('port') or '8443').strip()
            protocol = (data.get('protocol') or 'https').strip()
            path = (data.get('path') or '').strip()
            url = f'{protocol}://{domain}:{port}{path}'

        # 构建 headers
        request_headers = {}
        for h in headers:
            if isinstance(h, dict):
                name = (h.get('name') or '').strip()
                value = (h.get('value') or '').strip()
                if name:
                    request_headers[name] = value
        if 'Content-Type' not in request_headers and method == 'POST':
            request_headers['Content-Type'] = 'application/json'

        # 构建请求
        start_time = datetime.now()
        try:
            if method == 'GET':
                resp = http_requests.get(url, headers=request_headers, params=None, timeout=timeout, verify=False)
            elif method == 'POST':
                resp = http_requests.post(url, headers=request_headers, data=body, timeout=timeout, verify=False)
            elif method == 'PUT':
                resp = http_requests.put(url, headers=request_headers, data=body, timeout=timeout, verify=False)
            elif method == 'DELETE':
                resp = http_requests.delete(url, headers=request_headers, timeout=timeout, verify=False)
            else:
                resp = http_requests.request(method, url, headers=request_headers, data=body, timeout=timeout, verify=False)
        except http_requests.exceptions.SSLError:
            # SSL 错误再试一次，不验证证书
            resp = http_requests.request(method, url, headers=request_headers, data=body, timeout=timeout, verify=False)

        elapsed = (datetime.now() - start_time).total_seconds()

        # 解析响应
        response_text = resp.text
        response_json = None
        try:
            response_json = resp.json()
        except Exception:
            pass

        response_headers = dict(resp.headers)

        return jsonify({
            'success': True,
            'status_code': resp.status_code,
            'elapsed': round(elapsed, 3),
            'response_text': response_text,
            'response_json': response_json,
            'response_headers': response_headers,
            'url': url,
            'method': method,
        })

    except http_requests.exceptions.Timeout:
        return jsonify({'success': False, 'error': f'请求超时（{timeout}s）'}), 408
    except http_requests.exceptions.ConnectionError as e:
        return jsonify({'success': False, 'error': f'连接失败: {str(e)}'}), 502
    except Exception as e:
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/preview', methods=['POST'])
def api_preview():
    """察看结果树 - 发送一次真实请求，追加到历史日志"""
    global _result_seq
    try:
        data = request.get_json() or {}

        scene_name = (data.get('scene_name') or '性能测试').strip()
        domain = (data.get('domain') or '36.155.99.84').strip()
        port = (data.get('port') or '8443').strip()
        protocol = (data.get('protocol') or 'https').strip()
        path = (data.get('path') or '').strip()
        method = (data.get('method') or 'POST').strip().upper()
        json_body = data.get('json_body', '') or ''
        get_params = data.get('get_params') or []
        assertions = data.get('assertions') or []
        csv_params = data.get('csv_params') or []

        # ============ CSV 变量替换 ============
        # 从上传的 CSV 文件读取第一行数据，替换 ${varName} 占位符
        csv_var_values = {}  # varName -> value
        csv_warnings = []
        for c in csv_params:
            if not isinstance(c, dict):
                continue
            var_name = (c.get('var') or '').strip()
            file_path = (c.get('path') or '').strip()
            if not var_name or not file_path:
                continue
            try:
                # 路径可能已经是正斜杠，统一转成本系统分隔
                normalized = file_path.replace('/', os.sep).replace('\\', os.sep)
                if not os.path.exists(normalized):
                    csv_warnings.append(f'CSV 文件不存在: {file_path}')
                    continue
                with open(normalized, 'r', encoding='utf-8-sig') as f:
                    # 读取第一行数据（JMeter CSV 默认第一行就是数据，ignoreFirstLine=false）
                    first_line = f.readline().strip()
                    if first_line:
                        # 按逗号分割
                        values = [v.strip() for v in first_line.split(',')]
                        csv_var_values[var_name] = values[0] if values else ''
            except Exception as e:
                csv_warnings.append(f'读取 CSV 失败 {var_name}: {str(e)}')

        # 替换 JMeter 变量语法 ${varName} 和 ${varName:-default}
        import re
        def replace_jm_vars(text):
            if not text:
                return text
            def _sub(m):
                full = m.group(1)  # e.g. "userId" or "userId:default"
                if ':-' in full:
                    var, default = full.split(':-', 1)
                else:
                    var, default = full, m.group(0)  # 没值就保留原文本
                return csv_var_values.get(var.strip(), default)
            return re.sub(r'\$\{([^}]+)\}', _sub, text)

        # 替换 JSON body 和 path 中的变量
        json_body_resolved = replace_jm_vars(json_body)
        path_resolved = replace_jm_vars(path)
        get_params_resolved = []
        for p in get_params:
            if isinstance(p, dict):
                get_params_resolved.append({
                    'key': replace_jm_vars(p.get('key', '')),
                    'value': replace_jm_vars(p.get('value', '')),
                })

        # 如果有未替换的 ${xxx}，收集警告
        unresolved = re.findall(r'\$\{([^}:]+)(?::-[^}]*)?\}', json_body_resolved + '|' + path_resolved)
        unresolved = [v.strip() for v in unresolved if v.strip() not in csv_var_values]
        if unresolved:
            csv_warnings.append(f'未找到变量值: {", ".join(unresolved)}（已原样发送）')

        # 构建完整 URL（用变量替换后的 path）
        full_url = f"{protocol}://{domain}:{port}{path_resolved}"
        if method != 'POST' and get_params_resolved:
            qs = '&'.join(f"{p.get('key','')}={p.get('value','')}"
                         for p in get_params_resolved if isinstance(p, dict) and p.get('key'))
            if qs:
                full_url += ('&' if '?' in full_url else '?') + qs

        # 构建 headers
        headers = {'Content-Type': 'application/json'} if method == 'POST' else {}

        # 发送请求
        start_time = datetime.now()
        error_msg = None
        status_code = None
        elapsed_ms = 0
        response_text = ''
        response_headers = {}
        response_json = None

        try:
            if method == 'GET':
                resp = http_requests.get(full_url, headers=headers, timeout=30, verify=False)
            elif method == 'POST':
                resp = http_requests.post(full_url, headers=headers, data=json_body_resolved, timeout=30, verify=False)
            elif method == 'PUT':
                resp = http_requests.put(full_url, headers=headers, data=json_body_resolved, timeout=30, verify=False)
            elif method == 'DELETE':
                resp = http_requests.delete(full_url, headers=headers, timeout=30, verify=False)
            else:
                resp = http_requests.request(method, full_url, headers=headers, data=json_body_resolved, timeout=30, verify=False)

            elapsed_ms = (datetime.now() - start_time).total_seconds() * 1000
            status_code = resp.status_code
            response_text = resp.text
            response_headers = dict(resp.headers)
            try:
                response_json = resp.json()
            except Exception:
                pass
        except Exception as e:
            elapsed_ms = (datetime.now() - start_time).total_seconds() * 1000
            error_msg = str(e)

        # 校验断言
        assertion_results = []
        field_map = {
            'Assertion.response_data': '响应数据',
            'Assertion.response_code': '响应码',
            'Assertion.response_message': '响应消息',
            'Assertion.response_headers': '响应头',
            'Assertion.response_code_and_message': '响应码+消息',
        }
        pattern_map = {'1': '等于', '2': '包含', '3': '匹配', '4': '前缀', '5': '后缀'}

        for a in assertions:
            if not isinstance(a, dict):
                continue
            value = (a.get('value') or '').strip()
            if not value:
                continue
            field = a.get('field', 'Assertion.response_data')
            pattern = str(a.get('pattern') or '2')

            actual = ''
            if error_msg:
                actual = ''
            elif field == 'Assertion.response_data':
                actual = response_text
            elif field == 'Assertion.response_code':
                actual = str(status_code)
            elif field == 'Assertion.response_headers':
                actual = '\n'.join(f'{k}: {v}' for k, v in response_headers.items())
            elif field == 'Assertion.response_code_and_message':
                actual = str(status_code)

            passed = False
            if not error_msg:
                try:
                    if pattern == '1':
                        passed = value == actual
                    elif pattern == '2':
                        passed = value in actual
                    elif pattern == '3':
                        import re
                        passed = bool(re.search(value, actual))
                    elif pattern == '4':
                        passed = actual.startswith(value)
                    elif pattern == '5':
                        passed = actual.endswith(value)
                except Exception:
                    passed = False

            fn = field_map.get(field, field)
            pn = pattern_map.get(pattern, '包含')
            assertion_results.append({
                'desc': f'{fn} {pn} "{value}"',
                'passed': passed,
            })

        pass_count = sum(1 for r in assertion_results if r['passed'])
        fail_count = sum(1 for r in assertion_results if not r['passed'])

        # 判定整体状态
        if error_msg:
            overall = 'error'
        elif fail_count > 0:
            overall = 'assert_fail'
        elif status_code and status_code >= 400:
            overall = 'http_fail'
        else:
            overall = 'pass'

        # 格式化请求/响应体
        req_body_fmt = json_body_resolved
        if req_body_fmt:
            try:
                req_body_fmt = json.dumps(json.loads(req_body_fmt), indent=2, ensure_ascii=False)
            except Exception:
                pass

        resp_body_fmt = response_text
        if response_json:
            resp_body_fmt = json.dumps(response_json, indent=2, ensure_ascii=False)

        # 组装单条日志（完整数据）
        log_entry = {
            'id': 0,  # 稍后赋值
            'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'scene_name': scene_name,
            'method': method,
            'url': full_url,
            'status_code': status_code,
            'overall': overall,  # pass / http_fail / assert_fail / error
            'elapsed_ms': round(elapsed_ms, 1),
            'req_headers': headers,
            'req_body': req_body_fmt if req_body_fmt else '',
            'resp_headers': response_headers,
            'resp_body': resp_body_fmt,
            'error': error_msg,
            'assertions': assertion_results,
            'assert_pass': pass_count,
            'assert_fail': fail_count,
            'csv_warnings': csv_warnings,
            'csv_resolved_vars': csv_var_values,
        }

        # 追加到内存日志
        with _result_logs_lock:
            _result_seq += 1
            log_entry['id'] = _result_seq
            _result_logs.append(log_entry)
            if len(_result_logs) > MAX_RESULTS:
                _result_logs.pop(0)

        # 构建返回给前端的结果树（只给当前这条）
        status_cls = 'pass' if overall == 'pass' else 'fail'
        if overall == 'error':
            status_cls = 'error'

        tree_children = []
        tree_children.append({
            'name': '▶ 请求 Request',
            'type': 'section',
            'children': [
                {'name': f'Method: {method}', 'type': 'detail'},
                {'name': f'URL: {full_url}', 'type': 'detail'},
                {'name': 'Headers:', 'type': 'detail'},
                {'name': '\n'.join(f'{k}: {v}' for k, v in headers.items()) or '(无)', 'type': 'code'},
                {'name': 'Body:', 'type': 'detail'},
                {'name': req_body_fmt or '(无)', 'type': 'code'},
            ],
        })

        if error_msg:
            tree_children.append({
                'name': f'▶ 错误 Error ({elapsed_ms:.0f} ms)',
                'type': 'section',
                'children': [
                    {'name': f'❌ {error_msg}', 'type': 'error'},
                    {'name': f'耗时: {elapsed_ms:.0f} ms', 'type': 'info'},
                ],
            })
        else:
            tree_children.append({
                'name': f'▶ 响应 Response ({status_code}, {elapsed_ms:.0f} ms)',
                'type': 'section',
                'children': [
                    {'name': f'Status: {status_code}', 'type': 'detail',
                     'highlight': 'green' if (status_code or 0) < 400 else 'red'},
                    {'name': f'Content-Type: {response_headers.get("Content-Type", "-")}', 'type': 'detail'},
                    {'name': 'Response Headers:', 'type': 'detail'},
                    {'name': '\n'.join(f'{k}: {v}' for k, v in response_headers.items()), 'type': 'code'},
                    {'name': f'Response Body ({len(response_text)} bytes):', 'type': 'detail'},
                    {'name': resp_body_fmt, 'type': 'code'},
                ],
            })

        assert_tree = []
        if assertion_results:
            for r in assertion_results:
                mark = '✅ PASS' if r['passed'] else '❌ FAIL'
                assert_tree.append({
                    'name': f'{mark} | {r["desc"]}',
                    'type': 'assert_pass' if r['passed'] else 'assert_fail',
                })
        else:
            assert_tree.append({'name': '(未配置断言)', 'type': 'detail'})

        tree_children.append({
            'name': f'▶ 断言结果 ({pass_count} 通过 / {fail_count} 失败)',
            'type': 'section',
            'children': assert_tree,
        })

        tree = {
            'name': f'Sampler Result #{log_entry["id"]} - {scene_name}API',
            'type': 'sampler',
            'status': status_cls,
            'status_code': status_code,
            'elapsed_ms': round(elapsed_ms, 1),
            'assert_pass': pass_count,
            'assert_fail': fail_count,
            'overall': overall,
            'log_id': log_entry['id'],
            'children': tree_children,
        }

        return jsonify({
            'success': True,
            'result_tree': tree,
            'log_id': log_entry['id'],
            'total_logs': len(_result_logs),
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/results', methods=['GET'])
def api_results_list():
    """查看历史日志列表（倒序，最新在前）"""
    limit = int(request.args.get('limit', 200))
    with _result_logs_lock:
        logs = list(reversed(_result_logs[-limit:]))

    # 列表只返回摘要，详情按需取
    summary_list = []
    for l in logs:
        summary_list.append({
            'id': l['id'],
            'time': l['time'],
            'scene_name': l['scene_name'],
            'method': l['method'],
            'url': l['url'],
            'status_code': l['status_code'],
            'overall': l['overall'],
            'elapsed_ms': l['elapsed_ms'],
            'assert_pass': l['assert_pass'],
            'assert_fail': l['assert_fail'],
            'has_error': bool(l['error']),
            'error_summary': (l['error'] or '')[:80],
        })

    stats = {
        'total': len(_result_logs),
        'pass': sum(1 for l in _result_logs if l['overall'] == 'pass'),
        'http_fail': sum(1 for l in _result_logs if l['overall'] == 'http_fail'),
        'assert_fail': sum(1 for l in _result_logs if l['overall'] == 'assert_fail'),
        'error': sum(1 for l in _result_logs if l['overall'] == 'error'),
    }

    return jsonify({'success': True, 'logs': summary_list, 'stats': stats})


@app.route('/api/results/<int:log_id>', methods=['GET'])
def api_result_detail(log_id):
    """查看单条日志详情（完整请求/响应体）"""
    with _result_logs_lock:
        for l in _result_logs:
            if l['id'] == log_id:
                return jsonify({'success': True, 'log': l})

    return jsonify({'success': False, 'error': '日志不存在'}), 404


@app.route('/api/results', methods=['DELETE'])
def api_results_clear():
    """清空所有历史日志"""
    global _result_seq
    with _result_logs_lock:
        _result_logs.clear()
        _result_seq = 0
    return jsonify({'success': True, 'message': '已清空所有日志'})


@app.route('/api/download/<filename>')
def api_download(filename):
    """下载生成的 JMX 文件"""
    safe_name = os.path.basename(filename)
    filepath = os.path.join(OUTPUT_DIR, safe_name)
    if os.path.exists(filepath):
        return send_file(filepath, as_attachment=True, download_name=safe_name)
    return jsonify({'success': False, 'error': '文件不存在'}), 404


@app.route('/api/files')
def api_files():
    """列出已生成的文件"""
    files = []
    if os.path.exists(OUTPUT_DIR):
        for f in sorted(os.listdir(OUTPUT_DIR), reverse=True):
            fp = os.path.join(OUTPUT_DIR, f)
            if os.path.isfile(fp):
                files.append({
                    'name': f,
                    'size': os.path.getsize(fp),
                    'modified': datetime.fromtimestamp(os.path.getmtime(fp)).strftime('%Y-%m-%d %H:%M:%S'),
                })
    return jsonify({'success': True, 'files': files})


# 禁用 requests 的 SSL 警告
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"\n{'='*60}")
    print(f"JMeter 可视化脚本生成工具 - Web 版")
    print(f"访问地址: http://127.0.0.1:{port}")
    print(f"{'='*60}\n")
    app.run(host='0.0.0.0', port=port, debug=False)
