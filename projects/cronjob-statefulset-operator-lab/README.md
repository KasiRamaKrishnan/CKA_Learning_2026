# CronJobs, StatefulSets, and Operators Lab

A hands-on Kubernetes project for practicing scheduled workloads, stable
stateful workloads, and the controller pattern behind Operators.

The lab has three parts:

1. A three-replica NGINX StatefulSet gives each pod a stable name, DNS record,
   and persistent volume.
2. A standalone CronJob periodically checks all three StatefulSet pods.
3. A small Python Operator watches `WorkloadSchedule` custom resources and
   creates or reconciles a corresponding CronJob.

> **Exam note:** CronJobs and StatefulSets are useful CKA/CKAD workload topics.
> Custom resources and Operators are valuable Kubernetes ecosystem knowledge,
> but building an Operator is beyond the core CKA/CKAD exam objectives.

## Requirements

- A Kubernetes cluster and a working `kubectl` context.
- A default StorageClass that can provision persistent volumes.
- Docker, if you want to build and run the Operator inside the cluster.
- Python 3.10+ and pip, if you want to run the Operator on your workstation.

The examples use the `learning-lab` namespace. Run commands from this project
directory.

## Part 1: StatefulSet

Apply the namespace, headless Service, and StatefulSet:

```sh
kubectl apply -f manifests/00-namespace.yaml
kubectl apply -f manifests/10-statefulset.yaml
kubectl -n learning-lab rollout status statefulset/web
```

Inspect the stable identities and per-pod claims:

```sh
kubectl -n learning-lab get pods -l app=web -o wide
kubectl -n learning-lab get pvc
kubectl -n learning-lab get service web
```

Each pod serves a page identifying itself. Check all three through their
individual DNS names:

```sh
for pod in web-0 web-1 web-2; do
  kubectl -n learning-lab run "check-$pod" --rm -i --restart=Never \
    --image=busybox:1.36.1 -- \
    wget -qO- "http://$pod.web.learning-lab.svc.cluster.local"
done
```

Try deleting `web-1` and observe that the StatefulSet recreates it with the
same name and claim. Delete one claim only if you intend to discard that
replica's data.

## Part 2: Standalone CronJob

Create a CronJob that checks the three stable pod DNS names every five
minutes:

```sh
kubectl apply -f manifests/20-smoke-check-cronjob.yaml
kubectl -n learning-lab get cronjobs
```

For a quick lab run, change the schedule to `*/1 * * * *` with
`kubectl edit cronjob/web-smoke-check -n learning-lab`, then inspect the
resulting Jobs and logs:

```sh
kubectl -n learning-lab get jobs
kubectl -n learning-lab logs job/<job-name>
```

Restore the five-minute schedule when finished. Notice how
`concurrencyPolicy`, job history limits, and `restartPolicy` affect the
workload.

## Part 3: Operator and custom resource

The `WorkloadSchedule` CRD describes a schedule and a message. The Operator
turns each resource into a CronJob and periodically reconciles the CronJob if
its schedule or command drifts.

### Run the Operator in the cluster

Build the image from the `operator` directory and make it available to your
cluster. For a local Kind cluster:

```sh
docker build -t learning-operator:0.1.0 operator
kind load docker-image learning-operator:0.1.0
```

For Minikube, build into its image environment instead:

```sh
eval "$(minikube docker-env)"
docker build -t learning-operator:0.1.0 operator
```

Install the CRD and permissions before starting the Operator:

```sh
kubectl apply -f operator/00-crd.yaml
kubectl apply -f operator/10-rbac.yaml
kubectl apply -f operator/20-deployment.yaml
kubectl -n learning-lab rollout status deployment/workload-schedule-operator
```

Create a custom resource and inspect the CronJob it produces:

```sh
kubectl apply -f operator/30-sample.yaml
kubectl -n learning-lab get workloadschedules
kubectl -n learning-lab get cronjobs
kubectl -n learning-lab describe cronjob/daily-greeting-task
```

Edit `operator/30-sample.yaml` and apply it again with a different `schedule`
or `message`. The Operator should update the CronJob. You can also edit the
generated CronJob directly and watch the Operator restore its desired
configuration.

### Run the Operator locally (optional)

With the CRD and RBAC applied, install the Python dependencies and start the
controller using your current kubeconfig:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r operator/requirements.txt
kopf run operator/operator.py
```

In another terminal, apply `operator/30-sample.yaml`. Stop the local process
with Ctrl-C when done. Do not run both the in-cluster and local Operators at
the same time for this lab.

## Suggested exercises

1. Change the StatefulSet replica count and explain how pod names and PVCs
   change. Scale it back down and inspect the claims left behind.
2. Make the standalone CronJob run every minute, then suspend it and resume
   it. Compare Jobs created before and after the change.
3. Set the custom resource's schedule to every minute. Find the Job created
   by its Operator-managed CronJob and inspect its logs.
4. Change the custom resource message and verify reconciliation. Manually
   change the generated CronJob schedule and wait for the Operator to restore
   it.
5. Delete the `WorkloadSchedule` and observe Kubernetes garbage-collect its
   owned CronJob.
6. Describe what would happen if the controller pod were stopped: existing
   workloads continue running, but custom-resource changes are not reconciled
   until a controller is available.

## Cleanup

Delete the sample custom resource first, then the cluster-scoped CRD and lab
namespace:

```sh
kubectl delete -f operator/30-sample.yaml
kubectl delete -f operator/20-deployment.yaml
kubectl delete -f operator/10-rbac.yaml
kubectl delete -f operator/00-crd.yaml
kubectl delete namespace learning-lab
```

Deleting the namespace also deletes its PVCs and stored data. If you want to
keep the StatefulSet data, do not delete the namespace.
