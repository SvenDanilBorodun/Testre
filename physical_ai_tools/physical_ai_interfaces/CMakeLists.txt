cmake_minimum_required(VERSION 3.16)
project(physical_ai_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(std_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "msg/Detection.msg"
  "msg/HFOperationStatus.msg"
  "msg/SensorSnapshot.msg"
  "msg/TaskInfo.msg"
  "msg/TaskStatus.msg"
  "msg/WorkflowStatus.msg"
  "srv/CalibrationStatus.srv"
  "srv/CancelCalibration.srv"
  "srv/ControlHfServer.srv"
  "srv/DatenCommand.srv"
  "srv/GetDatasetList.srv"
  "srv/GetHFUser.srv"
  "srv/GetImageTopicList.srv"
  "srv/GetModelWeightList.srv"
  "srv/GetObjectCatalog.srv"
  "srv/GetPolicyList.srv"
  "srv/GetUserList.srv"
  "srv/MarkDestination.srv"
  "srv/SendCommand.srv"
  "srv/SetHFUser.srv"
  "srv/StartCalibration.srv"
  "srv/StartCloudInference.srv"
  "srv/StartWorkflow.srv"
  "srv/StopWorkflow.srv"
  "srv/WorkflowContinue.srv"
  "srv/WorkflowPause.srv"
  "srv/WorkflowSetBreakpoints.srv"
  "srv/WorkflowStep.srv"
  "srv/WorkshopCapturePose.srv"
  "srv/WorkshopHandGuide.srv"
  "srv/WorkshopJog.srv"
  "srv/WorkshopRecordControl.srv"
  "srv/WorkshopReplay.srv"
  DEPENDENCIES std_msgs
)

install(
  DIRECTORY msg srv
  DESTINATION share/${PROJECT_NAME}
)

ament_package()
