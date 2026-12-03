{{/* Name of the service. With the umbrella chart the alias (e.g. policy-service) is .Chart.Name. */}}
{{- define "svc.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "svc.selectorLabels" -}}
app.kubernetes.io/name: {{ include "svc.fullname" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "svc.labels" -}}
{{ include "svc.selectorLabels" . }}
app.kubernetes.io/part-of: insureco
app.kubernetes.io/component: {{ .Values.component }}
app.kubernetes.io/version: {{ include "svc.imageTag" . | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 }}
insureco.io/environment: {{ .Values.global.environment }}
{{- end -}}

{{- define "svc.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}
{{- default (include "svc.fullname" .) .Values.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "svc.imageTag" -}}
{{- default .Values.global.image.tag .Values.image.tag | default .Chart.AppVersion -}}
{{- end -}}

{{- define "svc.image" -}}
{{- $name := default (include "svc.fullname" .) .Values.image.name -}}
{{- $repo := printf "%s/%s" .Values.global.image.repositoryPrefix $name -}}
{{- if .Values.global.image.registry -}}
{{- printf "%s/%s:%s" .Values.global.image.registry $repo (include "svc.imageTag" .) -}}
{{- else -}}
{{- printf "%s:%s" $repo (include "svc.imageTag" .) -}}
{{- end -}}
{{- end -}}

{{/* Pod security context (docs/08-production.md). */}}
{{- define "svc.podSecurityContext" -}}
runAsNonRoot: true
runAsUser: 10001
runAsGroup: 10001
fsGroup: 10001
seccompProfile:
  type: RuntimeDefault
{{- end -}}

{{- define "svc.containerSecurityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
capabilities:
  drop: ["ALL"]
{{- end -}}

{{/* Env shared by the app container and the migration job. */}}
{{- define "svc.envFrom" -}}
{{- with .Values.global.sharedConfigMap }}
- configMapRef:
    name: {{ . }}
{{- end }}
- configMapRef:
    name: {{ include "svc.fullname" . }}-config
{{- if .Values.externalSecret.enabled }}
- secretRef:
    name: {{ include "svc.fullname" . }}-secrets
{{- end }}
{{- end -}}

{{- define "svc.env" -}}
- name: SERVICE_NAME
  value: {{ include "svc.fullname" . }}
- name: ENVIRONMENT
  value: {{ .Values.global.environment | quote }}
- name: AWS_REGION
  value: {{ .Values.global.awsRegion | quote }}
- name: POD_NAME
  valueFrom: { fieldRef: { fieldPath: metadata.name } }
- name: POD_NAMESPACE
  valueFrom: { fieldRef: { fieldPath: metadata.namespace } }
{{- if .Values.otel.enabled }}
- name: OTEL_SERVICE_NAME
  value: {{ include "svc.fullname" . }}
- name: OTEL_EXPORTER_OTLP_ENDPOINT
  value: {{ .Values.global.otel.endpoint | quote }}
- name: OTEL_EXPORTER_OTLP_PROTOCOL
  value: grpc
- name: OTEL_PROPAGATORS
  value: tracecontext,baggage,xray
- name: OTEL_RESOURCE_ATTRIBUTES
  value: {{ printf "deployment.environment=%s,service.namespace=insureco,service.version=%s,k8s.pod.name=$(POD_NAME),k8s.namespace.name=$(POD_NAMESPACE)" .Values.global.environment (include "svc.imageTag" .) | quote }}
{{- end }}
{{- with .Values.extraEnv }}
{{ toYaml . }}
{{- end }}
{{- end -}}

{{/* Mesh principal for a service account in the app namespace. */}}
{{- define "svc.principal" -}}
{{- printf "cluster.local/ns/%s/sa/%s" .ns .sa -}}
{{- end -}}
