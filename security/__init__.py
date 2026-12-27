"""
TECHNICAL: Package init for the security module. Completely isolated
           from /backend/ — no cross-imports allowed. Runs as a
           separate process. Exports SecurityMonitor and AnomalyLogger
           as the public interface.
PLAIN ENGLISH: Makes the security folder a standalone Python package
               that runs independently from the chess app.
Phase: 9 | Sprint: 9-1
"""
