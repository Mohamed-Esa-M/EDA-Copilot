// InterruptDialog.jsx
import React, { useEffect, useCallback } from "react";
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

const InterruptDialog = ({ open, onOpenChange, data, onSelect }) => {
  const [selectedVersion, setSelectedVersion] = React.useState("3.0");

  // Debug logging for props and lifecycle
  useEffect(() => {
    console.log('[InterruptDialog] Props changed - open:', open, 'data:', data);
    if (open && data?.run_status) {
      console.log('[InterruptDialog] Dialog opened with run_status:', data.run_status);
    }
    if (!open) {
      console.log('[InterruptDialog] Dialog closed');
    }
  }, [open, data]);

  const handleConfirm = useCallback(
    (e) => {
      e?.preventDefault();
      e?.stopPropagation();
      console.log('[InterruptDialog] Confirm clicked by USER - run_status:', data?.run_status, 'selectedVersion:', selectedVersion);
      if (data?.run_status === "version_select") {
        console.log('[InterruptDialog] Sending version choice:', selectedVersion);
        onSelect(selectedVersion);
      } else if (data?.run_status === "issues_found") {
        console.log('[InterruptDialog] Sending fix choice: fix');
        onSelect("fix");
      }
      onOpenChange(false);
    },
    [data, selectedVersion, onSelect, onOpenChange]
  );

  const handleSkip = useCallback(
    (e) => {
      e?.preventDefault();
      e?.stopPropagation();
      console.log('[InterruptDialog] Skip clicked by USER - run_status:', data?.run_status);
      if (data?.run_status === "issues_found") {
        console.log('[InterruptDialog] Sending skip choice: skip');
        onSelect("skip");
      }
      onOpenChange(false);
    },
    [data, onSelect, onOpenChange]
  );

  // Prevent rendering if no valid data
  if (!open || !data || !data.run_status) {
    // console.log('[InterruptDialog] Not rendering - invalid props:', { open, data });
    return null;
  }

  // Show loading state instead of closing immediately
  if (data?.run_status === "fixing") {
    return (
      <Dialog open={open} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Applying Fixes</DialogTitle>
            <DialogDescription>Applying fixes to the UPF code...</DialogDescription>
          </DialogHeader>
        </DialogContent>
      </Dialog>
    );
  }

  console.log('[InterruptDialog] Rendering with run_status:', data.run_status);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {data.run_status === "version_select"
              ? "Select UPF Version"
              : "Issues Found in UPF Code"}
          </DialogTitle>
          <DialogDescription>
            {data.run_status === "version_select"
              ? "Choose the UPF version before generation continues."
              : "The system found issues in the generated UPF code. Do you want to auto-fix them?"}
          </DialogDescription>
        </DialogHeader>

        {data.run_status === "version_select" && (
          <div className="my-4">
            <Select onValueChange={setSelectedVersion} value={selectedVersion}>
              <SelectTrigger>
                <SelectValue placeholder="Select UPF version" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="1.0">UPF 1.0</SelectItem>
                <SelectItem value="2.1">UPF 2.1</SelectItem>
                <SelectItem value="3.0">UPF 3.0 (Latest)</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}

        {data.run_status === "issues_found" && (
          <div className="my-4">
            <p className="mb-4 text-sm text-muted-foreground">
              {data.message?.slice(0, 200)}...
            </p>
            <div className="flex space-x-3">
              <Button variant="default" onClick={handleConfirm} type="button">
                Yes, Fix Issues
              </Button>
              <Button variant="secondary" onClick={handleSkip} type="button">
                No, Skip Fixes
              </Button>
            </div>
          </div>
        )}

        {data.run_status === "version_select" && (
          <DialogFooter>
            <Button onClick={handleConfirm} type="button">
              Confirm
            </Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
};

export default InterruptDialog;