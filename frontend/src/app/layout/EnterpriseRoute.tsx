import { SpaceProvider } from '../../features/spaces/SpaceProvider'
import EnterpriseShell from './EnterpriseShell'

export default function EnterpriseRoute() {
  return <SpaceProvider><EnterpriseShell /></SpaceProvider>
}
