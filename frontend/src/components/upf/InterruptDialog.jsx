import React from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const InterruptDialog = ({ open, onClose, type, onConfirm }) => {
  const [selectedVersion, setSelectedVersion] = React.useState("4.0");

  const handleConfirm = () => {
    if (type === "version_select") {
      onConfirm({ selected_version: selectedVersion });
    } else if (type === "fix_decide") {
      onConfirm({ fix_choice: "fix" });
    }
    onClose();
  };

  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {type === "version_select"
              ? "Select UPF Version"
              : "Issues Found in UPF Code"}
          </DialogTitle>
          <DialogDescription>
            {type === "version_select"
              ? "Choose the UPF version before generation continues."
              : "The system found issues in the generated UPF code. Do you want me to auto-fix them?"}
          </DialogDescription>
        </DialogHeader>

        {type === "version_select" && (
          <div className="my-4">
            <Select onValueChange={setSelectedVersion} value={selectedVersion}>
              <SelectTrigger>
                <SelectValue placeholder="Select UPF version" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="2.1">UPF 2.1</SelectItem>
                <SelectItem value="3.0">UPF 3.0</SelectItem>
                <SelectItem value="4.0">UPF 4.0 (Latest)</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}

        {type === "fix_decide" && (
          <div className="my-4 flex space-x-3">
            <Button
              variant="default"
              onClick={() => {
                onConfirm({ fix_choice: "fix" });
                onClose();
              }}
            >
              Yes, Fix Issues
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                onConfirm({ fix_choice: "no_fix" });
                onClose();
              }}
            >
              No, Skip
            </Button>
          </div>
        )}

        {type === "version_select" && (
          <DialogFooter>
            <Button onClick={handleConfirm}>Confirm</Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
};

export default InterruptDialog;
