import { FlaskConical } from "lucide-react";
import { LabConsole } from "./LabConsole";
import "./style.css";

export default {
  plugin: "labconnect",
  routes: {
    "/facility/:facilityId/lab-connect": ({
      facilityId,
    }: {
      facilityId: string;
    }) => <LabConsole key={facilityId} facility={facilityId} />,
  },
  navItems: [
    {
      id: "facility.labconnect",
      name: "Lab Connect",
      url: "lab-connect",
      icon: <FlaskConical size={16} />,
    },
  ],
};
