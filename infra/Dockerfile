FROM public.ecr.aws/lambda/python:3.12
COPY backend/requirements.txt ${LAMBDA_TASK_ROOT}/backend/requirements.txt
COPY backend/aws_integration/requirements.txt ${LAMBDA_TASK_ROOT}/backend/aws_integration/requirements.txt
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/backend/requirements.txt mangum==0.19.0
COPY backend/app ${LAMBDA_TASK_ROOT}/backend/app
COPY backend/aws_integration ${LAMBDA_TASK_ROOT}/backend/aws_integration
COPY backend/lambda_handler.py ${LAMBDA_TASK_ROOT}/backend/lambda_handler.py
CMD ["backend.lambda_handler.handler"]
